# Style checker

Checks the book against the style guide in
[issue #309](https://github.com/r-causal/causal-inference-in-R/issues/309).
It reports every finding as `file:line`, a rule id, a message, and a
suggested fix where there is one.

The checker has three layers:

1.  **Deterministic rules.** R code is checked on R's own parse tree
    (`utils::getParseData()`), chunk by chunk, so a rule sees calls,
    arguments, and pipelines rather than text. Prose rules run on the text
    outside code, math, links, and cross-references.
2.  **panache.** `panache lint` and `panache format --check` are run and
    folded into the same report.
3.  **LLM-assisted rules** for the parts of the guide that need judgment
    (captions, bold and italics, terminology, cross-references, notation).
    These are opt in, because they cost money and take minutes.

## Requirements

-   Python 3.11 or later (standard library only).
-   R 4.1 or later (base R only) for the code rules. Without `Rscript` the
    code rules are skipped with a note; `--no-r` skips them on purpose.
-   [panache](https://github.com/jolars/panache), optional. Skipped with a
    note when it is not installed; `--no-panache` skips it on purpose.
-   `codex` or `claude` on the `PATH`, only for the LLM-assisted rules.

## Running it

From the repository root:

``` bash
# every chapter and appendix
linter/stylecheck.py

# one file, or a directory
linter/stylecheck.py chapters/08-propensity-scores.qmd
linter/stylecheck.py chapters/

# only some rules, or all but some (globs allowed)
linter/stylecheck.py --select 'r-*' --select prose-data-set
linter/stylecheck.py --ignore 'panache-*'

# warnings only
linter/stylecheck.py --severity warning

# write reports as well as printing
linter/stylecheck.py --json report.json --markdown report.md

# list every rule
linter/stylecheck.py --list-rules
```

The same through `make`:

``` bash
make -C linter check
make -C linter check FILE=chapters/04-dags.qmd
make -C linter check ARGS="--select 'r-*'"
make -C linter report   # writes linter/reports/style-report.{md,json,txt}
make -C linter test
```

The exit status is 1 when there is a finding at or above `--fail-on`
(default `warning`), so `info` findings never fail a run on their own. Use
`--fail-on never` to always exit 0.

### LLM-assisted rules

``` bash
# deterministic rules plus the LLM-assisted rules
linter/stylecheck.py chapters/08-propensity-scores.qmd --llm

# the LLM-assisted rules on their own
linter/stylecheck.py chapters/08-propensity-scores.qmd --llm-only
make -C linter llm FILE=chapters/08-propensity-scores.qmd

# choose the command, the model, and the rules
linter/stylecheck.py chapters/04-dags.qmd --llm-only \
  --llm-backend claude --llm-model sonnet --llm-rules llm-caption-thorough
```

Each file is split into sections at headings (about 200 lines each). Every
section is sent, with line numbers and the rubric in
[`llm/rubric.md`](llm/rubric.md), to `codex exec` or `claude -p`, which must
answer with JSON that matches [`llm/schema.json`](llm/schema.json). The
backend defaults to whichever command is installed, `codex` first.

Two things keep the results usable:

-   Every finding must quote the text it is about. A finding whose quote is
    not in the section is dropped, and the quote is used to correct a line
    number that is slightly off.
-   Answers are cached in `linter/.cache/llm/` by the exact prompt, backend,
    and model, so checking an unchanged section again is free. Pass
    `--no-llm-cache` to ask again.

The `codex` backend is the one that has been run against the book; the
`claude` backend is covered by the tests with a stand-in command.

LLM findings are always `info`. Treat them as a reviewer's notes rather
than as errors: read each one before acting on it. A whole chapter takes a
few minutes; the whole book is roughly 100 sections.

## Rules

`linter/stylecheck.py --list-rules` prints this table.

### R code

| Rule | Checks |
|----|----|
| `r-tibble` | `tibble()` instead of `data.frame()` |
| `r-summarize` | `summarize()` instead of `summarise()` (and `summarise_*()`) |
| `r-if-else` | `if_else()` instead of `ifelse()` |
| `r-pipe` | the native pipe instead of `%>%` |
| `r-slice-sample` | `slice_sample()` instead of `sample_n()` and `sample_frac()` |
| `r-case-when-default` | `.default =` instead of `TRUE ~` in `case_when()` and `case_match()` |
| `r-explicit-test` | `if (x)` on a bare variable; compare 0/1 variables explicitly (info) |
| `r-comment-hashes` | comments start with one `#` |
| `r-comment-case` | comments start lowercase, except proper nouns and acronyms |
| `r-by-single` | `.by` with one variable; use `group_by()` |
| `r-ungroup-multi` | `ungroup()` after `group_by()` on two or more variables in the same pipeline; use `.by` or `.groups = "drop"` |
| `r-augment-newdata` | `augment(newdata = df)` where `df` is the data the model was fit to; use `data = df` |
| `r-gt-table` | `gt()` instead of `kable()` or `kbl()` |
| `r-parse-error` | an evaluated chunk that R cannot parse, so it was not checked (info) |


Notes on the rules that involve some inference:

-   `r-augment-newdata` follows the model back to its data. It reads
    `data = df` from the call that fit the model, either earlier in the same
    pipeline or where the model object was assigned anywhere in the file.
    `augment(newdata = clones)` for g-computation is left alone because
    `clones` is not the data the model was fit to. When the checker cannot
    tell what a model was fit to, it reports nothing.
-   `r-explicit-test` cannot know whether a variable is 0/1 or logical, so
    it is `info`. Names that read as logicals (`is_*`, `has_*`, ...) are
    skipped; the pattern is in `stylecheck.toml`.
-   `r-comment-case` looks at the first word of a comment. Proper nouns that
    may start a comment are listed in `stylecheck.toml`.
-   Display-only code fences (```` ```r ````) are checked when they parse
    and skipped silently when they do not.

### Quarto

| Rule | Checks |
|----|----|
| `quarto-echo-false` | `echo: false` without `code-fold`; prefer `code-fold: true` |
| `quarto-fig-caption` | a `fig-` chunk without `fig-cap`, a chunk that draws a figure with no caption, or an image with empty alt text |
| `quarto-tbl-caption` | a `tbl-` chunk without `tbl-cap`, a chunk that prints a table with no caption, or a markdown table with no `: caption` line |
| `quarto-caption-short` | a caption under 8 words (info) |
| `quarto-pkg-first-mention` | the first mention of a package in a chapter is not `` `{pkg}` `` |
| `quarto-pkg-repeat-format` | a later mention is still formatted as `` `{pkg}` `` |


-   `quarto-echo-false` skips chunks with `include: false` and chunks made
    only of setup calls (`status()`, `knitr::include_graphics()`,
    `library()`, ...; see `[echo]` in `stylecheck.toml`).
-   A chunk "draws a figure" when a top-level expression that is not an
    assignment calls a plotting function, or starts with a variable that
    holds a plot. The function lists are in `[captions]` in
    `stylecheck.toml`.
-   Package names come from `DESCRIPTION`, from `library()` and `pkg::`
    calls anywhere in the book, and from `[packages]` in `stylecheck.toml`.
    Names that are also ordinary words (survey, propensity, broom, here,
    ...) only count as a mention when followed by "package".

### Prose

| Rule | Checks |
|----|----|
| `prose-casual` | every "casual", in case it is a typo for "causal" (info) |
| `prose-data-frame` | "data frame", not "dataframe" |
| `prose-data-set` | "data set", not "dataset" |
| `prose-weighting-compound` | "upweighting" and "downweighting" as one word |
| `prose-multivalued` | "multivalued", not "multi-valued" |
| `prose-time-format` | "9 AM", not "9am", "9 am", or "9AM" |
| `prose-emh-case` | "Extra Magic Hours", "Extra Magic Morning", "Extra Magic Evening" capitalized |
| `prose-prior-reference` | phrases such as "as we saw", "in a later chapter", or "Chapter 4" in a sentence with no `@` cross-reference (info) |
| `prose-bold-repeat` | a term in bold that is already bold earlier in the chapter (info) |
| `math-po-notation` | superscript or subscript potential outcomes such as `Y^{a=1}`; use `Y(1)` (info) |


### panache

`panache format --check` differences are reported as `panache-format`, one
per changed hunk. `panache lint` findings are reported as `panache-<rule>`.

panache checks each file on its own, so it reports cross-references that
Quarto resolves at render time: targets in another chapter, subfigures
(`@fig-foo-1`), and table-caption labels (`: text {#tbl-foo}`). The checker
drops an `undefined-reference-label` report when the label is defined
anywhere in the book, which leaves only labels that really are missing.
Rules listed under `[panache] ignore` in `stylecheck.toml` are dropped too.

### LLM-assisted

| Rule | Checks |
|----|----|
| `llm-caption-thorough` | captions say what is in the figure or table, not only the idea behind it |
| `llm-bold-definition` | bold marks a term where it is defined, once |
| `llm-italic-emphasis` | italics are for emphasis, not definitions |
| `llm-exposure-outcome` | "exposure" and "outcome" as the generic terms |
| `llm-crossref` | prose that points elsewhere in the book uses a cross-reference |
| `llm-math-code-format` | math variables in `$...$`, code names in backticks |
| `llm-po-notation` | functional potential outcome notation |
| `llm-emm-dag-time-labels` | no time labels on the Extra Magic Morning DAG |


The wording of each rule, including what not to flag, is in
[`llm/rubric.md`](llm/rubric.md). Edit the rubric to tune a rule.

### Not checked

-   Preferring `if_else()` over a single-condition `case_when()` (raised in
    the issue comments, not in the checklist).
-   Whether `group_by()` would read better than `.by` for a long
    `summarize()`; `r-ungroup-multi` only reports `ungroup()`.

## Suppressing a finding

Inline, in an HTML comment in prose or an R comment in code:

``` markdown
This chapter is about *casual* inference. <!-- style-ignore: prose-casual -->

<!-- style-ignore: quarto-tbl-caption -->
| a | b |
|---|---|

<!-- style-ignore-start: prose-* -->
Anything in here is skipped for the prose rules.
<!-- style-ignore-end -->

<!-- style-ignore-file: prose-data-set -->
```

``` r
legacy <- data.frame(x = 1) # style-ignore: r-tibble
```

A directive on a line with other text covers that line. A directive on a
line of its own covers the next line. Rule names can be globs, several
rules are separated by commas, and `all` covers every rule.

Or add a line to [`allowlist.txt`](allowlist.txt):

```         
rule-glob  path-glob  [text that must appear on the flagged line]
```

``` text
prose-casual chapters/*.qmd *casual* inference
r-comment-case chapters/06-stats-models-ci.qmd
```

The allowlist keeps the chapters free of checker comments and does not
depend on line numbers. A full run notes any allowlist entry that no longer
matches anything. `--no-allowlist` shows everything, including findings
suppressed inline.

## Configuration

[`stylecheck.toml`](stylecheck.toml) holds the lists the rules consult:
proper nouns for comments, functions that may hide behind `echo: false`,
functions that draw figures and tables, package names, package names that
are also ordinary words, and panache rules to drop.

## Layout

```         
linter/
  stylecheck.py        command line entry point
  stylecheck.toml      configuration
  allowlist.txt        intentional findings
  Makefile
  stylecheck/          the checker
    qmd.py             Quarto parser: prose, chunks, chunk options
    prose.py           prose and math rules
    quarto.py          captions, tables, package mentions
    rcode.py           runs r/code_rules.R over the chunks
    panache.py         panache lint and format
    llm.py             LLM-assisted rules
    suppress.py        inline directives and the allowlist
    report.py          text, JSON, and markdown output
    rules.py           the rule table
  r/code_rules.R       parse-based rules for R code
  llm/rubric.md        instructions for the LLM-assisted rules
  llm/schema.json      the JSON an answer must match
  tests/               test suite and fixtures
```

To add a rule, add it to `stylecheck/rules.py`, implement it (`prose.py`
for text, `r/code_rules.R` for code), add a marked line to
`tests/fixtures/bad.qmd` and the compliant form to `tests/fixtures/good.qmd`,
and run `make -C linter test`. A test fails if a deterministic rule has no
line in `bad.qmd`.

## Running it in CI

The deterministic rules need only Python and R, so they fit in a small
workflow. The book does not pass yet, so start by reporting without
failing, then tighten it rule by rule.

``` yaml
name: style

on:
  pull_request:
  push:
    branches: [main]

permissions:
  contents: read

jobs:
  style:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"
      - uses: r-lib/actions/setup-r@v2
        with:
          use-public-rspm: true
      - name: Test the checker
        run: make -C linter test
      - name: Check the book
        run: >
          linter/stylecheck.py --no-panache --fail-on never
          --markdown style-report.md --json style-report.json
      - name: Add the report to the job summary
        if: always()
        run: head -c 900000 style-report.md >> "$GITHUB_STEP_SUMMARY"
      - uses: actions/upload-artifact@v4
        if: always()
        with:
          name: style-report
          path: style-report.*
```

Notes for turning it on:

-   No R packages are needed; the code rules use base R only.
-   `--no-panache` leaves formatting to the existing `panache` workflow. To
    fold panache into this report instead, install it in the job and drop
    the flag.
-   To make the job fail, replace `--fail-on never` with a list of the rules
    that are already clean, for example
    `--select r-pipe --select r-tibble --select prose-multivalued`, and add
    rules as the chapters are fixed. Dropping `--select` altogether fails on
    any warning.
-   To check only the files a pull request changes, pass them as arguments:
    `linter/stylecheck.py $(git diff --name-only origin/main... -- '*.qmd')`.
-   Leave the LLM-assisted rules out of the workflow that runs on every
    push. If they are wanted in CI, run them from a manually triggered
    workflow (`workflow_dispatch`) with the backend's API key as a secret,
    and cache `linter/.cache/llm` between runs so unchanged sections are not
    sent again.

## History

An earlier prototype (`linter/style_linter.py` on the `fix_error` branch,
never merged) matched regular expressions against each line of each code
block. It covered about half of the guide and could not tell code from
strings and comments or see how calls fit together, which the grouping,
`augment()`, `case_when()`, and caption rules all need. This version keeps
its rule coverage and command line shape and replaces the matching with
R's parser.
