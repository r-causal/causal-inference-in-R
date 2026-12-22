"""Suppress findings with inline directives or an allowlist file.

Inline directives live in an HTML comment (prose) or an R comment (code):

    <!-- style-ignore: prose-casual -->          this line, or the next line
                                                 when the comment stands alone
    # style-ignore: r-if-else, r-pipe            the same, inside a chunk
    <!-- style-ignore-file: prose-data-set -->   the whole file
    <!-- style-ignore-start: quarto-* -->        a region, closed by
    <!-- style-ignore-end -->                    style-ignore-end

Rule names may be shell-style globs; `all` matches every rule.

The allowlist is a text file with one entry per line:

    rule-glob  path-glob  [text that must appear on the flagged line]
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from fnmatch import fnmatch
from pathlib import Path

from .findings import Finding

DIRECTIVE_RE = re.compile(r"style-ignore(-file|-start|-end)?(?::\s*([A-Za-z0-9_*?,\s-]+?))?\s*(?:-->|$)")
STANDALONE_RE = re.compile(r"^\s*(?:<!--.*-->|#(?!\|).*)\s*$")


def _rules(text: str | None) -> list[str]:
    rules = [r.strip() for r in (text or "all").split(",") if r.strip()]
    return ["*" if r == "all" else r for r in rules]


def _matches(rule: str, patterns: list[str]) -> bool:
    return any(fnmatch(rule, pattern) for pattern in patterns)


class InlineSuppressions:
    def __init__(self, lines: list[str]):
        self.file_rules: list[str] = []
        self.line_rules: dict[int, list[str]] = {}
        open_region: list[str] | None = None
        pending: list[str] = []
        for number, line in enumerate(lines, start=1):
            match = DIRECTIVE_RE.search(line) if "style-ignore" in line else None
            if pending and line.strip() and not match:
                self.line_rules.setdefault(number, []).extend(pending)
                pending = []
            if open_region is not None:
                self.line_rules.setdefault(number, []).extend(open_region)
            if not match:
                continue
            kind, rules = match.group(1), _rules(match.group(2))
            if kind == "-file":
                self.file_rules.extend(rules)
            elif kind == "-start":
                open_region = rules
            elif kind == "-end":
                open_region = None
            else:
                self.line_rules.setdefault(number, []).extend(rules)
                if STANDALONE_RE.match(line):
                    pending.extend(rules)

    def suppressed(self, finding: Finding) -> bool:
        if _matches(finding.rule, self.file_rules):
            return True
        return _matches(finding.rule, self.line_rules.get(finding.line, []))


@dataclass
class AllowEntry:
    rule: str
    path: str
    text: str
    used: bool = False


class Allowlist:
    def __init__(self, path: Path | None):
        self.entries: list[AllowEntry] = []
        if path is None or not Path(path).exists():
            return
        for line in Path(path).read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            parts = line.split(None, 2)
            if len(parts) < 2:
                continue
            self.entries.append(AllowEntry(parts[0], parts[1], parts[2] if len(parts) > 2 else ""))

    def suppressed(self, finding: Finding, relative_path: str) -> bool:
        for entry in self.entries:
            if not fnmatch(finding.rule, entry.rule):
                continue
            if not (fnmatch(relative_path, entry.path) or fnmatch(Path(relative_path).name, entry.path)):
                continue
            if entry.text and entry.text not in finding.excerpt:
                continue
            entry.used = True
            return True
        return False

    def unused(self) -> list[AllowEntry]:
        return [entry for entry in self.entries if not entry.used]
