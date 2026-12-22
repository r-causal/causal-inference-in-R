"""Tests for the style checker.

The fixture `bad.qmd` marks every expected finding next to the line that
causes it, so the deterministic rules are tested by comparing the set of
(line, rule) pairs the checker reports with the set the fixture declares.
`good.qmd` holds the compliant form of each rule and must produce nothing.
"""

from __future__ import annotations

import io
import json
import os
import re
import stat
import sys
import tempfile
import unittest
from collections import Counter
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

LINTER = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(LINTER))

from stylecheck import cli, config, llm, panache, prose, quarto, rcode, report  # noqa: E402
from stylecheck.findings import Finding  # noqa: E402
from stylecheck.qmd import mask, parse  # noqa: E402
from stylecheck.suppress import Allowlist, InlineSuppressions  # noqa: E402

FIXTURES = Path(__file__).resolve().parent / "fixtures"
EXPECT_RE = re.compile(r"expect(?:\+(\d+))?:\s*([a-z0-9, -]+?)\s*(?:-->|$)")
KNOWN_PACKAGES = {"ggdag", "halfmoon", "survey", "broom", "ggplot2", "propensity", "tidyverse", "here"}


def expected(path: Path) -> Counter:
    pairs: Counter = Counter()
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        match = EXPECT_RE.search(line)
        if match:
            for rule in match.group(2).split(","):
                pairs[(number + int(match.group(1) or 0), rule.strip())] += 1
    return pairs


def deterministic(path: Path) -> list[Finding]:
    settings = config.load()
    doc = parse(path)
    findings = prose.check(doc, settings)
    findings += quarto.check_captions(doc, settings)
    findings += quarto.check_packages(doc, settings, KNOWN_PACKAGES)
    findings += rcode.check([doc], settings)
    return findings


@unittest.skipUnless(rcode.available(), "Rscript is not installed")
class DeterministicRules(unittest.TestCase):
    maxDiff = None

    @classmethod
    def setUpClass(cls):
        cls.bad = deterministic(FIXTURES / "bad.qmd")
        cls.good = deterministic(FIXTURES / "good.qmd")

    def test_bad_fixture_reports_exactly_the_marked_findings(self):
        actual = Counter((f.line, f.rule) for f in self.bad)
        want = expected(FIXTURES / "bad.qmd")
        missing = sorted((want - actual).elements())
        extra = sorted((actual - want).elements())
        self.assertEqual((missing, extra), ([], []), "missing findings, unexpected findings")

    def test_every_deterministic_rule_is_exercised(self):
        from stylecheck.rules import RULES

        covered = {rule for _, rule in expected(FIXTURES / "bad.qmd")}
        deterministic_rules = {r for r, (kind, _, _) in RULES.items() if kind in ("code", "quarto", "prose")}
        self.assertEqual(deterministic_rules - covered, set())

    def test_good_fixture_is_clean(self):
        self.assertEqual([(f.line, f.rule, f.message) for f in self.good], [])

    def test_suggestions(self):
        by_rule = {f.rule: f for f in self.bad}
        self.assertEqual(by_rule["r-tibble"].suggestion, "tibble()")
        self.assertEqual(by_rule["prose-multivalued"].suggestion, "multivalued")
        self.assertEqual(by_rule["quarto-echo-false"].suggestion, "#| code-fold: true")
        times = sorted(f.suggestion for f in self.bad if f.rule == "prose-time-format")
        self.assertEqual(times, ["10 PM", "11 AM", "9 AM"])
        weights = sorted(f.suggestion for f in self.bad if f.rule == "prose-weighting-compound")
        self.assertEqual(weights, ["downweighted", "upweighted"])
        self.assertIn("# capitalized comment", by_rule["r-comment-case"].suggestion)


class Parsing(unittest.TestCase):
    def test_chunk_options_and_lines(self):
        doc = parse(
            "x.qmd",
            '---\ntitle: t\n---\n\ntext\n\n```{r}\n#| label: fig-a\n#| fig-cap: >\n#|   One line\n#|   and another.\n#| echo: false\nplot(1)\n```\nmore\n',
        )
        chunk = doc.chunks[0]
        self.assertEqual(chunk.label, "fig-a")
        self.assertEqual(chunk.options["fig-cap"], "One line and another.")
        self.assertTrue(chunk.is_false("echo"))
        self.assertEqual((chunk.header_line, chunk.code_start, chunk.code), (7, 13, ["plot(1)"]))
        self.assertEqual([n for n, _ in doc.prose_lines()], [4, 5, 6, 15])

    def test_knitr_style_options(self):
        doc = parse("x.qmd", "```{r setup, echo=FALSE}\n#| eval = FALSE\n1\n```\n")
        chunk = doc.chunks[0]
        self.assertEqual(chunk.label, "setup")
        self.assertTrue(chunk.is_false("echo") and chunk.is_false("eval"))

    def test_mask_keeps_columns(self):
        text = "Use `dataset` and $Y^1$ at [link](http://dataset.com) for @fig-dataset."
        masked = mask(text)
        self.assertEqual(len(masked), len(text))
        self.assertNotIn("dataset", masked)


class Suppression(unittest.TestCase):
    def finding(self, line, rule="prose-data-set"):
        return Finding("x.qmd", line, rule, "m", excerpt="the dataset")

    def test_inline_directives(self):
        lines = [
            "a dataset <!-- style-ignore: prose-data-set -->",  # 1: same line
            "<!-- style-ignore: prose-* -->",  # 2: standalone, covers the next line
            "a dataset",  # 3
            "a dataset",  # 4: not covered
            "<!-- style-ignore-start: all -->",  # 5
            "a dataset",  # 6
            "<!-- style-ignore-end -->",  # 7
            "a dataset",  # 8
            "x <- data.frame() # style-ignore: r-tibble",  # 9
        ]
        inline = InlineSuppressions(lines)
        self.assertTrue(inline.suppressed(self.finding(1)))
        self.assertTrue(inline.suppressed(self.finding(3)))
        self.assertFalse(inline.suppressed(self.finding(4)))
        self.assertTrue(inline.suppressed(self.finding(6)))
        self.assertFalse(inline.suppressed(self.finding(8)))
        self.assertTrue(inline.suppressed(self.finding(9, "r-tibble")))
        self.assertFalse(inline.suppressed(self.finding(9, "r-pipe")))
        self.assertFalse(inline.suppressed(self.finding(1, "prose-casual")))

    def test_file_directive(self):
        inline = InlineSuppressions(["<!-- style-ignore-file: prose-data-set, r-pipe -->", "a dataset"])
        self.assertTrue(inline.suppressed(self.finding(2)))
        self.assertTrue(inline.suppressed(self.finding(40, "r-pipe")))
        self.assertFalse(inline.suppressed(self.finding(2, "prose-casual")))

    def test_allowlist(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "allow.txt"
            path.write_text(
                "# comment\nprose-data-set chapters/01-*.qmd the dataset\nr-* appendices/*.qmd\nprose-casual x.qmd never\n"
            )
            allow = Allowlist(path)
            self.assertTrue(allow.suppressed(self.finding(1), "chapters/01-intro.qmd"))
            self.assertFalse(allow.suppressed(self.finding(1), "chapters/02-next.qmd"))
            self.assertTrue(allow.suppressed(self.finding(1, "r-pipe"), "appendices/A.qmd"))
            other = Finding("x.qmd", 1, "prose-data-set", "m", excerpt="different text")
            self.assertFalse(allow.suppressed(other, "chapters/01-intro.qmd"))
            self.assertEqual([e.rule for e in allow.unused()], ["prose-casual"])


class Panache(unittest.TestCase):
    def test_labels_defined_anywhere_in_the_book_resolve(self):
        docs = [
            parse("a.qmd", "# One {#sec-one}\n\n```{r}\n#| label: fig-dag\n#| layout-ncol: 2\n1\n```\n"),
            parse("b.qmd", "| a |\n|---|\n| 1 |\n\n: A caption. {#tbl-sens}\n"),
        ]
        labels = panache.book_labels(docs)
        self.assertEqual(labels, {"sec-one", "fig-dag", "tbl-sens"})
        for label in ("sec-one", "fig-dag-2", "tbl-sens"):
            self.assertTrue(panache._resolves(label, labels))
        self.assertFalse(panache._resolves("sec-estimand", labels))

    def test_short_format_is_parsed(self):
        match = panache.LINT_RE.match("/x/chapters/a.qmd:75:11: warning[undefined-reference-label]: Label '@fig-x' not found")
        self.assertEqual(match.group(2, 5), ("75", "undefined-reference-label"))


class Reports(unittest.TestCase):
    findings = [
        Finding("chapters/a.qmd", 3, "r-pipe", "use `|>` instead of `%>%`", "warning", "|>", 4),
        Finding("chapters/a.qmd", 9, "prose-casual", "check", "info"),
        Finding("chapters/b.qmd", 1, "r-pipe", "use `|>` instead of `%>%`", "warning", "|>", 2),
    ]

    def test_text(self):
        out = report.text(self.findings, suppressed=2)
        self.assertIn("chapters/a.qmd:3:4: warning [r-pipe] use `|>` instead of `%>%`", out)
        self.assertIn("fix: |>", out)
        self.assertIn("3 findings (2 warning, 1 info) in 2 files; 2 suppressed", out)

    def test_json(self):
        payload = json.loads(report.as_json(self.findings, 2, 5))
        self.assertEqual(payload["summary"]["by_rule"], {"r-pipe": 2, "prose-casual": 1})
        self.assertEqual(payload["findings"][0]["file"], "chapters/a.qmd")
        self.assertEqual(set(payload["findings"][0]), {"file", "line", "col", "rule", "severity", "message", "suggestion", "source", "excerpt"})

    def test_markdown_groups_by_rule(self):
        out = report.markdown(self.findings, 0, 5)
        self.assertIn("| [`r-pipe`](#r-pipe) | code | warning | 2 |", out)
        self.assertLess(out.index("## r-pipe"), out.index("## prose-casual"))
        self.assertIn("| `chapters/b.qmd:1` | use `\\|>` instead of `%>%` | `\\|>` |", out)


FAKE_ANSWER = {
    "findings": [
        {"line": 5, "rule": "llm-caption-thorough", "quote": "A DAG.", "message": "Names a topic only.", "suggestion": "Describe the nodes.", "confidence": "high"},
        {"line": 2, "rule": "llm-crossref", "quote": "as we saw earlier", "message": "No cross-reference.", "suggestion": "Use @sec-x.", "confidence": "medium"},
        {"line": 3, "rule": "llm-crossref", "quote": "text that is not in the file", "message": "Invented.", "suggestion": "", "confidence": "low"},
        {"line": 3, "rule": "not-a-rule", "quote": "Body", "message": "Unknown rule.", "suggestion": "", "confidence": "low"},
    ]
}
LLM_DOC = "# Title\n\nBody text, as we saw earlier.\n\n```{r}\n#| label: fig-x\n#| fig-cap: \"A DAG.\"\nggdag(dag)\n```\n"


class LlmChecks(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.bin = root / "bin"
        self.bin.mkdir()
        self.log = root / "calls.log"
        answer = json.dumps(FAKE_ANSWER)
        # stand-ins for the real commands: record the call, answer with JSON
        self.script(
            "codex",
            f"""import sys
args = sys.argv[1:]
open({str(self.log)!r}, "a").write("codex " + sys.stdin.read()[:0] + " ".join(args[:2]) + "\\n")
open(args[args.index("--output-last-message") + 1], "w").write({answer!r})
""",
        )
        self.script(
            "claude",
            f"""import json, sys
open({str(self.log)!r}, "a").write("claude\\n")
print(json.dumps({{"type": "result", "result": "", "structured_output": json.loads({answer!r})}}))
""",
        )
        self.old_path = os.environ["PATH"]
        os.environ["PATH"] = f"{self.bin}{os.pathsep}{self.old_path}"
        self.addCleanup(os.environ.__setitem__, "PATH", self.old_path)
        self.old_cache = llm.CACHE_DIR
        llm.CACHE_DIR = root / "cache"
        self.addCleanup(setattr, llm, "CACHE_DIR", self.old_cache)
        self.doc = parse(str(root / "chapter.qmd"), LLM_DOC)

    def script(self, name, body):
        path = self.bin / name
        path.write_text(f"#!{sys.executable}\n{body}")
        path.chmod(path.stat().st_mode | stat.S_IEXEC)

    def run_backend(self, backend):
        with redirect_stderr(io.StringIO()):
            return llm.check([self.doc], {self.doc.path: "chapter.qmd"}, backend=backend)

    def test_backends_return_located_findings(self):
        for backend in ("codex", "claude"):
            with self.subTest(backend=backend):
                found = sorted((f.line, f.rule) for f in self.run_backend(backend))
                # the quote moves each finding to its real line; unknown rules
                # and quotes that are not in the text are dropped
                self.assertEqual(found, [(3, "llm-crossref"), (7, "llm-caption-thorough")])

    def test_findings_are_info_with_suggestions(self):
        finding = [f for f in self.run_backend("codex") if f.rule == "llm-crossref"][0]
        self.assertEqual((finding.severity, finding.source, finding.suggestion), ("info", "llm", "Use @sec-x."))
        self.assertIn("medium confidence", finding.message)

    def test_answers_are_cached(self):
        self.run_backend("codex")
        self.run_backend("codex")
        self.assertEqual(self.log.read_text().count("codex"), 1)

    def test_prompt_has_numbered_lines_and_rubric(self):
        prompt = llm.build_prompt(self.doc, 1, 9, llm.LLM_RULES, "chapter.qmd")
        self.assertIn('7| #| fig-cap: "A DAG."', prompt)
        self.assertIn("llm-exposure-outcome", prompt)

    def test_sections_split_at_headings_and_cover_the_file(self):
        text = "\n".join(f"## Section {i}\n" + "line\n" * 150 for i in range(4))
        doc = parse("long.qmd", text)
        parts = llm.sections(doc)
        self.assertGreater(len(parts), 1)
        self.assertEqual(parts[0][0], 1)
        self.assertEqual(parts[-1][1], len(doc.lines))
        for (_, end), (start, _) in zip(parts, parts[1:]):
            self.assertEqual(start, end + 1)
            self.assertTrue(doc.lines[start - 1].startswith("## "))

    def test_parse_answer_accepts_fenced_json(self):
        self.assertEqual(llm._parse_answer('```json\n{"findings": []}\n```'), {"findings": []})


@unittest.skipUnless(rcode.available(), "Rscript is not installed")
class CommandLine(unittest.TestCase):
    def run_cli(self, *args):
        out = io.StringIO()
        with redirect_stdout(out), redirect_stderr(io.StringIO()):
            code = cli.main([*args, "--no-panache"])
        return code, out.getvalue()

    def test_exit_codes_and_filters(self):
        bad = str(FIXTURES / "bad.qmd")
        code, out = self.run_cli(bad, "--select", "r-pipe", "--format", "json")
        payload = json.loads(out)
        self.assertEqual(code, 1)
        self.assertEqual(payload["summary"]["by_rule"], {"r-pipe": 4})
        code, _ = self.run_cli(bad, "--select", "prose-casual")
        self.assertEqual(code, 0)  # info findings do not fail by default
        code, _ = self.run_cli(bad, "--select", "prose-casual", "--fail-on", "info")
        self.assertEqual(code, 1)
        code, _ = self.run_cli(bad, "--select", "r-pipe", "--fail-on", "never")
        self.assertEqual(code, 0)

    def test_good_fixture_passes(self):
        code, out = self.run_cli(str(FIXTURES / "good.qmd"))
        self.assertEqual(code, 0, out)

    def test_inline_suppression_and_report_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            page = Path(tmp) / "page.qmd"
            page.write_text(
                "# T\n\nA dataset here. <!-- style-ignore: prose-data-set -->\nA dataset there.\n\n"
                "```{r}\n#| label: a\nx <- data.frame() # style-ignore: r-tibble\ny <- data.frame()\n```\n"
            )
            json_path, md_path = Path(tmp) / "r.json", Path(tmp) / "r.md"
            code, out = self.run_cli(str(page), "--json", str(json_path), "--markdown", str(md_path))
            payload = json.loads(json_path.read_text())
            self.assertEqual(code, 1)
            self.assertEqual([(f["line"], f["rule"]) for f in payload["findings"]], [(4, "prose-data-set"), (9, "r-tibble")])
            self.assertEqual(payload["summary"]["suppressed"], 2)
            self.assertIn("## r-tibble", md_path.read_text())
            self.assertIn("2 suppressed", out)


if __name__ == "__main__":
    unittest.main()
