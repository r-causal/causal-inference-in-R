# Parse-based style checks for R code chunks.
#
# usage: Rscript code_rules.R <manifest.tsv> <settings.tsv> <output.tsv>
#
# The manifest has one row per chunk: the file it came from, where its code
# starts, and the chunk options the checks need. Each chunk's code is read
# from `code_path`. Findings are written as tab-separated rows of
# file, line, col, rule, severity, message, suggestion.

args <- commandArgs(trailingOnly = TRUE)
manifest <- utils::read.delim(
  args[[1]],
  stringsAsFactors = FALSE,
  quote = "",
  colClasses = "character"
)
settings_raw <- utils::read.delim(
  args[[2]],
  header = FALSE,
  stringsAsFactors = FALSE,
  quote = "",
  colClasses = "character"
)
settings <- stats::setNames(settings_raw[[2]], settings_raw[[1]])
setting_list <- function(key) strsplit(settings[[key]], ",", fixed = TRUE)[[1]]

findings <- list()
add_finding <- function(
  file,
  line,
  col,
  rule,
  severity,
  message,
  suggestion = ""
) {
  findings[[length(findings) + 1]] <<- data.frame(
    file = file,
    line = line,
    col = col,
    rule = rule,
    severity = severity,
    message = message,
    suggestion = suggestion,
    stringsAsFactors = FALSE
  )
}

# parse data helpers -----------------------------------------------------

new_tree <- function(code) {
  exprs <- tryCatch(
    parse(text = code, keep.source = TRUE),
    error = function(e) e
  )
  if (inherits(exprs, "error")) {
    return(NULL)
  }
  pd <- utils::getParseData(exprs)
  if (is.null(pd) || nrow(pd) == 0) {
    return(NULL)
  }
  pd <- pd[order(pd$line1, pd$col1, -pd$line2, -pd$col2), ]
  rownames(pd) <- as.character(pd$id)
  # comments are attached to the tree with negative parents; keep them apart
  code_pd <- pd[pd$token != "COMMENT", ]
  list(
    pd = pd,
    kids = split(code_pd$id, code_pd$parent),
    token = stats::setNames(pd$token, pd$id),
    text = stats::setNames(pd$text, pd$id),
    parent = stats::setNames(pd$parent, pd$id),
    line = stats::setNames(pd$line1, pd$id),
    col = stats::setNames(pd$col1, pd$id)
  )
}

chr <- function(id) as.character(id)
kids <- function(tree, id) {
  out <- tree$kids[[chr(id)]]
  if (is.null(out)) integer() else out
}
tok <- function(tree, id) unname(tree$token[chr(id)])
txt <- function(tree, id) unname(tree$text[chr(id)])
up <- function(tree, id) unname(tree$parent[chr(id)])

# the name of a bare symbol expression, or NA
bare_symbol <- function(tree, id) {
  if (tok(tree, id) == "SYMBOL") {
    return(txt(tree, id))
  }
  k <- kids(tree, id)
  if (length(k) == 1 && tok(tree, k) == "SYMBOL") {
    return(txt(tree, k))
  }
  if (length(k) == 3 && tok(tree, k[[1]]) == "'('") {
    return(bare_symbol(tree, k[[2]]))
  }
  NA_character_
}

# the function name if `id` is a call expression, else NA
call_name <- function(tree, id) {
  k <- kids(tree, id)
  if (length(k) < 3 || tok(tree, k[[2]]) != "'('") {
    return(NA_character_)
  }
  head <- kids(tree, k[[1]])
  fn <- head[tok(tree, head) == "SYMBOL_FUNCTION_CALL"]
  if (length(fn) == 0) NA_character_ else txt(tree, fn[[1]])
}

# arguments of a call as a list of list(name, id)
call_args <- function(tree, id) {
  k <- kids(tree, id)
  k <- k[-c(1, 2, length(k))]
  out <- list()
  name <- ""
  for (child in k) {
    token <- tok(tree, child)
    if (token == "SYMBOL_SUB") {
      name <- txt(tree, child)
      next
    }
    if (token == "EQ_SUB") {
      next
    }
    if (token == "','") {
      name <- ""
      next
    }
    out[[length(out) + 1]] <- list(name = name, id = child)
    name <- ""
  }
  out
}

is_pipe <- function(tree, id) {
  token <- tok(tree, id)
  token == "PIPE" || (token == "SPECIAL" && txt(tree, id) %in% c("%>%", "%<>%", "%T>%"))
}

# the steps of a pipeline ending at `id`, left to right
pipe_steps <- function(tree, id) {
  k <- kids(tree, id)
  if (length(k) == 3 && is_pipe(tree, k[[2]])) {
    return(c(pipe_steps(tree, k[[1]]), k[[3]]))
  }
  id
}

# the outermost pipeline that `id` is a step of, as a vector of steps
enclosing_pipeline <- function(tree, id) {
  top <- id
  repeat {
    parent <- up(tree, top)
    if (is.na(parent) || parent <= 0) {
      break
    }
    k <- kids(tree, parent)
    if (length(k) == 3 && is_pipe(tree, k[[2]])) {
      top <- parent
    } else {
      break
    }
  }
  pipe_steps(tree, top)
}

descendants <- function(tree, id) {
  out <- integer()
  stack <- id
  while (length(stack) > 0) {
    current <- stack[[1]]
    stack <- stack[-1]
    out <- c(out, current)
    stack <- c(kids(tree, current), stack)
  }
  out
}

calls_within <- function(tree, id) {
  ids <- descendants(tree, id)
  ids <- ids[tree$token[chr(ids)] == "SYMBOL_FUNCTION_CALL"]
  unname(tree$text[chr(ids)])
}

is_assignment <- function(tree, id) {
  any(tok(tree, kids(tree, id)) %in% c("LEFT_ASSIGN", "EQ_ASSIGN", "RIGHT_ASSIGN"))
}

# rules --------------------------------------------------------------------

renamed_functions <- list(
  data.frame = c("r-tibble", "use `tibble()` instead of `data.frame()`", "tibble()"),
  summarise = c("r-summarize", "use `summarize()` instead of `summarise()`", "summarize()"),
  ifelse = c("r-if-else", "use `if_else()` instead of `ifelse()`", "if_else()"),
  sample_n = c("r-slice-sample", "use `slice_sample(n = )` instead of `sample_n()`", "slice_sample(n = )"),
  sample_frac = c(
    "r-slice-sample",
    "use `slice_sample(prop = )` instead of `sample_frac()`",
    "slice_sample(prop = )"
  ),
  kable = c("r-gt-table", "use `gt()` for code-based tables instead of `kable()`", "gt()"),
  kbl = c("r-gt-table", "use `gt()` for code-based tables instead of `kbl()`", "gt()")
)

check_tokens <- function(tree, emit) {
  pd <- tree$pd
  for (i in which(pd$token == "SYMBOL_FUNCTION_CALL")) {
    name <- pd$text[[i]]
    if (grepl("^summarise(_|$)", name)) {
      fixed <- sub("^summarise", "summarize", name)
      emit(
        pd$line1[[i]],
        pd$col1[[i]],
        "r-summarize",
        "warning",
        sprintf("use `%s()` instead of `%s()`", fixed, name),
        paste0(fixed, "()")
      )
    } else if (!is.null(renamed_functions[[name]])) {
      rule <- renamed_functions[[name]]
      emit(pd$line1[[i]], pd$col1[[i]], rule[[1]], "warning", rule[[2]], rule[[3]])
    }
  }
  for (i in which(pd$token == "SPECIAL" & pd$text == "%>%")) {
    emit(pd$line1[[i]], pd$col1[[i]], "r-pipe", "warning", "use `|>` instead of `%>%`", "|>")
  }
}

check_comments <- function(tree, emit, proper_nouns) {
  pd <- tree$pd
  for (i in which(pd$token == "COMMENT")) {
    comment <- pd$text[[i]]
    if (grepl("^#[|'>!]", comment)) {
      next
    }
    if (grepl("^##+", comment) && !grepl("^#+\\s*$", comment)) {
      emit(
        pd$line1[[i]],
        pd$col1[[i]],
        "r-comment-hashes",
        "warning",
        "start comments with a single `#`",
        sub("^#+\\s*", "# ", comment)
      )
    }
    body <- sub("^#+\\s*", "", comment)
    first <- sub("[[:space:]].*$", "", body)
    word <- gsub("[[:punct:]]+$", "", first)
    if (!grepl("^[A-Z][a-z']+$", word)) {
      next
    }
    if (word %in% proper_nouns) {
      next
    }
    emit(
      pd$line1[[i]],
      pd$col1[[i]],
      "r-comment-case",
      "warning",
      sprintf("comments are lowercase except proper nouns (\"%s\")", word),
      sub(word, tolower(word), sub("^#+\\s*", "# ", comment), fixed = TRUE)
    )
  }
}

check_case_when <- function(tree, emit) {
  pd <- tree$pd
  for (id in pd$id[pd$token == "expr"]) {
    name <- call_name(tree, id)
    if (is.na(name) || !name %in% c("case_when", "case_match")) {
      next
    }
    for (arg in call_args(tree, id)) {
      k <- kids(tree, arg$id)
      if (arg$name != "" || length(k) != 3 || tok(tree, k[[2]]) != "'~'") {
        next
      }
      lhs <- kids(tree, k[[1]])
      is_true <- length(lhs) == 1 &&
        ((tok(tree, lhs) == "NUM_CONST" && txt(tree, lhs) == "TRUE") ||
          (tok(tree, lhs) == "SYMBOL" && txt(tree, lhs) == "T"))
      if (is_true) {
        emit(
          tree$line[[chr(arg$id)]],
          tree$col[[chr(arg$id)]],
          "r-case-when-default",
          "warning",
          sprintf("use `.default = ` instead of `TRUE ~ ` in `%s()`", name),
          ".default = "
        )
      }
    }
  }
}

check_explicit_test <- function(tree, emit, logical_pattern) {
  pd <- tree$pd
  for (i in which(pd$token %in% c("IF", "WHILE"))) {
    siblings <- kids(tree, pd$parent[[i]])
    if (length(siblings) < 3) {
      next
    }
    condition <- siblings[[3]]
    negated <- FALSE
    name <- bare_symbol(tree, condition)
    if (is.na(name)) {
      k <- kids(tree, condition)
      if (length(k) == 2 && tok(tree, k[[1]]) == "'!'") {
        name <- bare_symbol(tree, k[[2]])
        negated <- TRUE
      }
    }
    if (is.na(name) || grepl(logical_pattern, name)) {
      next
    }
    emit(
      tree$line[[chr(condition)]],
      tree$col[[chr(condition)]],
      "r-explicit-test",
      "info",
      sprintf(
        "`%s (%s%s)` tests a bare variable; if `%s` is 0/1, compare explicitly",
        tolower(pd$token[[i]]),
        if (negated) "!" else "",
        name,
        name
      ),
      sprintf("%s (%s == %s)", tolower(pd$token[[i]]), name, if (negated) "0" else "1")
    )
  }
}

check_by <- function(tree, emit) {
  pd <- tree$pd
  for (i in which(pd$token == "SYMBOL_SUB" & pd$text == ".by")) {
    siblings <- kids(tree, pd$parent[[i]])
    position <- match(pd$id[[i]], siblings)
    if (is.na(position) || position + 2 > length(siblings)) {
      next
    }
    value <- siblings[[position + 2]]
    name <- bare_symbol(tree, value)
    if (is.na(name)) {
      inner <- call_name(tree, value)
      if (!is.na(inner) && inner == "c") {
        inner_args <- call_args(tree, value)
        if (length(inner_args) == 1) {
          name <- bare_symbol(tree, inner_args[[1]]$id)
        }
      }
    }
    if (is.na(name)) {
      next
    }
    emit(
      pd$line1[[i]],
      pd$col1[[i]],
      "r-by-single",
      "warning",
      sprintf("grouping by one variable (`%s`): use `group_by()` instead of `.by`", name),
      sprintf("group_by(%s) |> ...", name)
    )
  }
}

check_ungroup <- function(tree, emit) {
  pd <- tree$pd
  for (id in pd$id[pd$token == "expr"]) {
    name <- call_name(tree, id)
    if (is.na(name) || name != "ungroup") {
      next
    }
    steps <- enclosing_pipeline(tree, id)
    position <- match(id, steps)
    if (is.na(position) || position < 2) {
      next
    }
    summarized <- FALSE
    for (j in rev(seq_len(position - 1))) {
      step_name <- call_name(tree, steps[[j]])
      if (is.na(step_name)) {
        next
      }
      if (step_name %in% c("summarize", "summarise", "reframe")) {
        summarized <- TRUE
      }
      if (step_name != "group_by") {
        next
      }
      arguments <- call_args(tree, steps[[j]])
      n_groups <- sum(vapply(arguments, function(a) !startsWith(a$name, "."), logical(1)))
      if (j == 1) {
        # called as group_by(data, ...): the first argument is the data
        n_groups <- n_groups - 1
      }
      if (n_groups >= 2) {
        emit(
          tree$line[[chr(id)]],
          tree$col[[chr(id)]],
          "r-ungroup-multi",
          "warning",
          sprintf(
            "`ungroup()` after grouping by %d variables: use `.by`%s instead",
            n_groups,
            if (summarized) " or `.groups = \"drop\"`" else ""
          ),
          if (summarized) ".by = c(...) or .groups = \"drop\"" else ".by = c(...)"
        )
      }
      break
    }
  }
}

# which data frame each model object was fit to, across a whole file
model_data <- function(tree, known) {
  pd <- tree$pd
  for (id in pd$id[pd$token == "expr"]) {
    if (!is_assignment(tree, id)) {
      next
    }
    k <- kids(tree, id)
    target <- if (tok(tree, k[[2]]) == "RIGHT_ASSIGN") k[[3]] else k[[1]]
    value <- if (tok(tree, k[[2]]) == "RIGHT_ASSIGN") k[[1]] else k[[3]]
    target <- bare_symbol(tree, target)
    if (is.na(target)) {
      next
    }
    data <- fitted_data(tree, pipe_steps(tree, value))
    if (!is.na(data)) {
      known[[target]] <- data
    }
  }
  known
}

# the symbol passed as `data =` in a sequence of pipeline steps
fitted_data <- function(tree, steps) {
  for (j in rev(seq_along(steps))) {
    if (is.na(call_name(tree, steps[[j]]))) {
      next
    }
    for (arg in call_args(tree, steps[[j]])) {
      if (arg$name != "data") {
        next
      }
      name <- bare_symbol(tree, arg$id)
      if (!is.na(name)) {
        return(name)
      }
      inner <- kids(tree, arg$id)
      if (length(inner) == 1 && tok(tree, inner) == "PLACEHOLDER" && j > 1) {
        return(bare_symbol(tree, steps[[1]]))
      }
    }
  }
  NA_character_
}

check_augment <- function(tree, emit, known) {
  pd <- tree$pd
  for (id in pd$id[pd$token == "expr"]) {
    name <- call_name(tree, id)
    if (is.na(name) || name != "augment") {
      next
    }
    arguments <- call_args(tree, id)
    new_data <- NA_character_
    model <- NA_character_
    for (arg in arguments) {
      if (arg$name == "newdata") {
        new_data <- bare_symbol(tree, arg$id)
      } else if (arg$name == "" && is.na(model)) {
        model <- bare_symbol(tree, arg$id)
      }
    }
    if (is.na(new_data)) {
      next
    }
    steps <- enclosing_pipeline(tree, id)
    position <- match(id, steps)
    original <- NA_character_
    if (!is.na(position) && position > 1) {
      before <- steps[seq_len(position - 1)]
      original <- fitted_data(tree, before)
      if (is.na(original)) {
        model <- bare_symbol(tree, before[[length(before)]])
      }
    }
    if (is.na(original) && !is.na(model) && !is.null(known[[model]])) {
      original <- known[[model]]
    }
    if (!is.na(original) && original == new_data) {
      emit(
        tree$line[[chr(id)]],
        tree$col[[chr(id)]],
        "r-augment-newdata",
        "warning",
        sprintf(
          "`augment(newdata = %s)` passes the data the model was fit to; use `data = %s`",
          new_data,
          new_data
        ),
        sprintf("augment(data = %s)", new_data)
      )
    }
  }
}

top_level <- function(tree) {
  kids(tree, 0)
}

# does the chunk print a figure or a table?
chunk_output <- function(tree, figure_pattern, table_pattern, plot_vars) {
  figure <- FALSE
  table <- FALSE
  for (id in top_level(tree)) {
    if (tok(tree, id) != "expr") {
      next
    }
    calls <- calls_within(tree, id)
    draws <- any(grepl(figure_pattern, calls))
    tabulates <- any(grepl(table_pattern, calls))
    if (is_assignment(tree, id)) {
      k <- kids(tree, id)
      target <- bare_symbol(tree, k[[1]])
      has_function <- any(tok(tree, descendants(tree, id)) == "FUNCTION")
      if (!is.na(target) && draws && !has_function) {
        plot_vars <- union(plot_vars, target)
      }
      next
    }
    if (any(tok(tree, descendants(tree, id)) == "FUNCTION")) {
      next
    }
    terminals <- descendants(tree, id)
    terminals <- terminals[tok(tree, terminals) != "expr"]
    head <- terminals[[1]]
    if (tok(tree, head) == "SYMBOL" && txt(tree, head) %in% plot_vars && !tabulates) {
      draws <- TRUE
    }
    figure <- figure || (draws && !tabulates)
    table <- table || tabulates
  }
  list(figure = figure, table = table, plot_vars = plot_vars)
}

only_exempt_calls <- function(tree, exempt) {
  for (id in top_level(tree)) {
    if (tok(tree, id) != "expr") {
      next
    }
    name <- call_name(tree, id)
    if (is.na(name) || !name %in% exempt) {
      return(FALSE)
    }
  }
  TRUE
}

# driver -------------------------------------------------------------------

proper_nouns <- setting_list("proper_nouns")
exempt <- setting_list("echo_exempt")
logical_pattern <- settings[["logical_name_pattern"]]
figure_pattern <- settings[["figure_functions"]]
table_pattern <- settings[["table_functions"]]

for (file in unique(manifest$file)) {
  rows <- manifest[manifest$file == file, ]
  trees <- lapply(rows$code_path, function(path) {
    new_tree(paste(readLines(path, warn = FALSE), collapse = "\n"))
  })

  known <- list()
  for (tree in trees) {
    if (!is.null(tree)) {
      known <- model_data(tree, known)
    }
  }

  plot_vars <- character()
  for (i in seq_len(nrow(rows))) {
    row <- rows[i, ]
    tree <- trees[[i]]
    offset <- as.integer(row$code_start) - 1L
    header <- as.integer(row$header_line)
    executable <- row$executable == "1"
    evaluated <- row$evaluated == "1"
    emit <- function(line, col, rule, severity, message, suggestion = "") {
      add_finding(file, line + offset, col, rule, severity, message, suggestion)
    }
    emit_header <- function(line, rule, severity, message, suggestion = "") {
      add_finding(file, line, 1L, rule, severity, message, suggestion)
    }

    echo_line <- as.integer(row$echo_false_line)
    hidden <- echo_line > 0 && row$code_fold != "1" && row$included == "1"

    if (is.null(tree)) {
      has_code <- any(nzchar(trimws(readLines(row$code_path, warn = FALSE))))
      if (executable && evaluated && has_code) {
        emit_header(header, "r-parse-error", "info", "could not parse this chunk; code checks were skipped")
      }
      if (hidden && has_code) {
        emit_header(
          echo_line,
          "quarto-echo-false",
          "warning",
          "prefer `code-fold: true` over `echo: false`",
          "#| code-fold: true"
        )
      }
      next
    }

    check_tokens(tree, emit)
    check_comments(tree, emit, proper_nouns)
    check_case_when(tree, emit)
    check_explicit_test(tree, emit, logical_pattern)
    check_by(tree, emit)
    check_ungroup(tree, emit)
    check_augment(tree, emit, known)

    if (!executable) {
      next
    }
    if (hidden && !only_exempt_calls(tree, exempt)) {
      emit_header(
        echo_line,
        "quarto-echo-false",
        "warning",
        "prefer `code-fold: true` over `echo: false`",
        "#| code-fold: true"
      )
    }
    output <- chunk_output(tree, figure_pattern, table_pattern, plot_vars)
    plot_vars <- output$plot_vars
    if (evaluated && row$included == "1" && !startsWith(row$label, "fig-") && !startsWith(row$label, "tbl-")) {
      if (output$figure && row$fig_cap != "1") {
        emit_header(
          header,
          "quarto-fig-caption",
          "warning",
          "chunk draws a figure but has no `fig-cap` (and no `fig-` label)",
          "#| label: fig-...\n#| fig-cap: ..."
        )
      }
      if (output$table && row$tbl_cap != "1") {
        emit_header(
          header,
          "quarto-tbl-caption",
          "warning",
          "chunk prints a table but has no `tbl-cap` (and no `tbl-` label)",
          "#| label: tbl-...\n#| tbl-cap: ..."
        )
      }
    }
  }
}

out <- if (length(findings) > 0) {
  do.call(rbind, findings)
} else {
  data.frame(
    file = character(),
    line = integer(),
    col = integer(),
    rule = character(),
    severity = character(),
    message = character(),
    suggestion = character()
  )
}
clean <- function(x) gsub("\t", " ", gsub("\n", "\\\\n", x))
out$message <- clean(out$message)
out$suggestion <- clean(out$suggestion)
utils::write.table(
  out,
  args[[3]],
  sep = "\t",
  quote = FALSE,
  row.names = FALSE,
  col.names = FALSE
)
