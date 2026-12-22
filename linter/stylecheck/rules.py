"""Every rule the checker can report: id -> (kind, default severity, description)."""

RULES = {
    # R code, checked on the parse tree of each chunk
    "r-tibble": ("code", "warning", "Use `tibble()` instead of `data.frame()`."),
    "r-summarize": ("code", "warning", "Use `summarize()` instead of `summarise()`."),
    "r-if-else": ("code", "warning", "Use `if_else()` instead of `ifelse()`."),
    "r-pipe": ("code", "warning", "Use `|>` instead of `%>%`."),
    "r-slice-sample": ("code", "warning", "Use `slice_sample()` instead of `sample_n()` or `sample_frac()`."),
    "r-case-when-default": ("code", "warning", "In `case_when()`, use `.default =` instead of `TRUE ~`."),
    "r-explicit-test": ("code", "info", "Test 0/1 variables explicitly: `if (x == 1)`, not `if (x)`."),
    "r-comment-hashes": ("code", "warning", "Comments start with a single `#`."),
    "r-comment-case": ("code", "warning", "Comments are lowercase except for proper nouns."),
    "r-by-single": ("code", "warning", "When grouping by one variable, use `group_by()` over `.by`."),
    "r-ungroup-multi": (
        "code",
        "warning",
        "After grouping by several variables, use `.by` or `.groups = \"drop\"` instead of `ungroup()`.",
    ),
    "r-augment-newdata": (
        "code",
        "warning",
        "Pass the data a model was fit to as `augment(data = )`; keep `newdata` for new data.",
    ),
    "r-gt-table": ("code", "warning", "Use `gt()` for code-based tables instead of `kable()`."),
    "r-parse-error": ("code", "info", "A chunk could not be parsed, so its code was not checked."),
    # Quarto structure
    "quarto-echo-false": ("quarto", "warning", "For hidden code, prefer `code-fold: true` over `echo: false`."),
    "quarto-fig-caption": ("quarto", "warning", "Every figure has a caption."),
    "quarto-tbl-caption": ("quarto", "warning", "Every table has a caption."),
    "quarto-caption-short": ("quarto", "info", "A caption this short is unlikely to describe the figure or table."),
    "quarto-pkg-first-mention": (
        "quarto",
        "warning",
        "The first mention of a package in a chapter is written `{pkg}`.",
    ),
    "quarto-pkg-repeat-format": (
        "quarto",
        "warning",
        "After its first mention, a package name is plain text.",
    ),
    # prose
    "prose-casual": ("prose", "info", 'Check each "casual" is not a typo for "causal".'),
    "prose-data-frame": ("prose", "warning", 'Write "data frame" with a space.'),
    "prose-data-set": ("prose", "warning", 'Write "data set" with a space.'),
    "prose-weighting-compound": ("prose", "warning", 'Write "upweighting" and "downweighting" as one word.'),
    "prose-multivalued": ("prose", "warning", 'Write "multivalued", not "multi-valued".'),
    "prose-time-format": ("prose", "warning", 'Write times as "9 AM", not "9am".'),
    "prose-emh-case": (
        "prose",
        "warning",
        'Capitalize "Extra Magic Hours" and "Extra Magic Morning/Evening".',
    ),
    "prose-prior-reference": (
        "prose",
        "info",
        "Prose that points elsewhere in the book should use a cross-reference.",
    ),
    "prose-bold-repeat": ("prose", "info", "A defined term is bold only the first time."),
    "math-po-notation": ("prose", "info", "Potential outcomes use the functional style, `Y(1)`."),
    # panache
    "panache-format": ("panache", "warning", "The file differs from what `panache format` writes."),
    "panache-*": ("panache", "warning", "Any other `panache lint` rule, reported under its own name."),
    # LLM-assisted (opt in with --llm)
    "llm-caption-thorough": ("llm", "info", "Captions describe what is actually in the figure or table."),
    "llm-bold-definition": ("llm", "info", "Bold marks a term where it is defined, and only there."),
    "llm-italic-emphasis": ("llm", "info", "Italics are for emphasis, not for definitions."),
    "llm-exposure-outcome": ("llm", "info", 'Prefer "exposure" and "outcome" as the generic terms.'),
    "llm-crossref": ("llm", "info", "References to other parts of the book use `@sec-`/`@fig-`/`@tbl-`."),
    "llm-math-code-format": ("llm", "info", "Math variables are in `$...$`; code variables are in backticks."),
    "llm-po-notation": ("llm", "info", "Potential outcomes use the functional style, `Y(1)`."),
    "llm-emm-dag-time-labels": ("llm", "info", "The Extra Magic Morning DAG has no time labels."),
}

LLM_RULES = [rule for rule, (kind, _, _) in RULES.items() if kind == "llm"]


def describe(rule: str) -> str:
    if rule in RULES:
        return RULES[rule][2]
    if rule.startswith("panache-"):
        return f"`panache lint` rule `{rule.removeprefix('panache-')}`."
    return ""
