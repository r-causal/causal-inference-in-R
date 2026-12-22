You are copyediting one section of *Causal Inference in R*, a Quarto book,
against the book's style guide. Report only violations of the rules below.
Do not report anything else: no grammar, wording, or code-style advice, and
no praise. Do not use tools or read other files; everything you need is in
this message. When a rule is not clearly violated, report nothing. An empty
list is a good answer.

Each line of the section starts with its line number in the file, then `|`.
Report the line number of the offending text and a short exact quote from
that line.

## Rules

`llm-caption-thorough`
: Every figure and table caption (`fig-cap`, `tbl-cap`, `: caption {#tbl-x}`,
  `![caption](path)`) says what is actually in the figure or table: what the
  axes, points, lines, colors, rows, and columns are, not only the idea
  behind it. Flag a caption that only names a topic ("A DAG for the
  example"), that does not match the code or table next to it, or that a
  reader could not interpret without the surrounding prose. Suggest a fuller
  caption based on the chunk's code.

`llm-bold-definition`
: Bold marks a term at the point where it is defined, once. Flag bold used
  for emphasis, for a term that is not being defined there, or for a term
  already defined in bold earlier (a list of terms already bolded earlier in
  the chapter is given below when there are any). Also flag a key term that
  the text clearly defines with no bold at all, but only for terms the
  chapter is teaching, not every phrase that gets explained. Bold run-in
  headings at the start of a list item or paragraph, and bold inside callout
  titles, are fine.

`llm-italic-emphasis`
: Italics are for emphasis (and titles of works), not for definitions. Flag
  a term in italics at the point where the text defines it; it should be
  bold.

`llm-exposure-outcome`
: The generic words for the cause and the effect are "exposure" and
  "outcome". Flag generic uses of "treatment", "treated/untreated",
  "intervention", "response", or "dependent/independent variable" where
  "exposure"/"exposed/unexposed" or "outcome" would work. Do not flag them
  when they are the natural term for the specific example (a drug treatment
  in a trial), part of an established name ("average treatment effect",
  "treatment effect", "ATT", "inverse probability of treatment weighting"),
  a quotation, or in code.

`llm-crossref`
: When the prose says something was or will be discussed elsewhere in the
  book ("as we saw earlier", "we'll come back to this in a later chapter",
  "in Chapter 4", "the figure above"), it should use a Quarto
  cross-reference (`@sec-...`, `@fig-...`, `@tbl-...`). Flag such prose when
  the same sentence has no cross-reference. References to something a few
  lines away in the same section ("the code above") are fine.

`llm-math-code-format`
: Mathematical variable names are wrapped in `$...$`; names of variables,
  functions, and arguments in code are wrapped in backticks. Flag a math
  variable written as plain text or in backticks (for example "the
  exposure X" or "`Y`" when it is the mathematical outcome), and a code
  name written as plain text or as math (for example a column name such as
  park_extra_magic_morning without backticks).

`llm-po-notation`
: Potential outcomes use the functional style: `Y(1)`, `Y(0)`, `Y(x)`. Flag
  superscript or subscript styles such as `Y^1`, `Y^{a=1}`, `Y_1`, `Y_{x}`
  when they denote potential outcomes.

`llm-emm-dag-time-labels`
: DAGs for the Extra Magic Morning example (exposure
  `park_extra_magic_morning`, outcome the posted or actual wait time) do not
  label nodes or axes with times or time ordering, because the timing of
  those variables is not known. Flag code or captions for that DAG that add
  time labels.

## Output

Return JSON with one key, `findings`: a list of objects with `line`, `rule`,
`quote` (at most 12 words copied exactly from that line), `message` (one
sentence), `suggestion` (a concrete fix, or an empty string), and
`confidence` (`high`, `medium`, or `low`).
