"""Deterministic checks on Quarto structure: captions, tables, package mentions."""

from __future__ import annotations

import re

from .findings import Finding
from .qmd import Document, mask

IMAGE_RE = re.compile(r"!\[([^\]]*)\]\(([^)]*)\)")
TABLE_CAPTION_RE = re.compile(r"^\s*(?::|Table:)\s*\S")
LIBRARY_RE = re.compile(r"\b(?:library|require|requireNamespace)\(\s*[\"']?([A-Za-z][\w.]*)[\"']?\s*[,)]")
NAMESPACE_RE = re.compile(r"(?<![\w.])([A-Za-z][\w.]*)::")
FORMATTED_PKG_RE = re.compile(
    r"`\{([A-Za-z][\w.]*)\}`|\{`([A-Za-z][\w.]*)`\}|\{\[([A-Za-z][\w.]*)\]\([^)]*\)\}"
)


def _finding(doc, line, col, rule, severity, message, suggestion=""):
    return Finding(doc.path, line, rule, message, severity, suggestion, col + 1, excerpt=doc.lines[line - 1].strip())


def used_packages(doc: Document) -> set[str]:
    """Packages a document loads or calls with `pkg::`."""
    packages: set[str] = set()
    for chunk in doc.chunks:
        if chunk.lang != "r":
            continue
        for line in chunk.code:
            code = line.split("#", 1)[0]
            packages.update(LIBRARY_RE.findall(code))
            packages.update(NAMESPACE_RE.findall(code))
    return packages


def check_captions(doc: Document, config: dict) -> list[Finding]:
    findings: list[Finding] = []
    short = config.get("captions", {}).get("short_caption_words", 8)

    for chunk in doc.chunks:
        if not chunk.executable:
            continue
        for prefix, key, noun in (("fig-", "fig-cap", "figure"), ("tbl-", "tbl-cap", "table")):
            if chunk.label.startswith(prefix) and not chunk.has(key):
                findings.append(
                    _finding(
                        doc,
                        chunk.header_line,
                        0,
                        f"quarto-{prefix}caption",
                        "warning",
                        f"chunk `{chunk.label}` has no `{key}`; every {noun} needs a caption",
                        f"#| {key}: ...",
                    )
                )
            if chunk.has(key) and not chunk.has("fig-subcap" if key == "fig-cap" else "tbl-subcap"):
                caption = chunk.options[key].strip()
                words = len(caption.split())
                if 0 < words < short and not caption.startswith("!expr"):
                    findings.append(
                        _finding(
                            doc,
                            chunk.option_lines[key],
                            0,
                            "quarto-caption-short",
                            "info",
                            f"{key} is only {words} words; a caption should say what the {noun} shows",
                        )
                    )

    # markdown images and pipe tables
    prose = dict(doc.prose_lines())
    for number, raw in prose.items():
        for match in IMAGE_RE.finditer(raw):
            if not match.group(1).strip():
                findings.append(
                    _finding(
                        doc,
                        number,
                        match.start(),
                        "quarto-fig-caption",
                        "warning",
                        f"image `{match.group(2)}` has no caption",
                        "![caption](path){#fig-label}",
                    )
                )

    def is_row(line: int) -> bool:
        return line in prose and prose[line].lstrip().startswith(("|", "+-", "+="))

    def nearby(line: int, step: int) -> str:
        while line in prose and not prose[line].strip():
            line += step
        return prose.get(line, "")

    number = 1
    while number <= len(doc.lines):
        if not is_row(number):
            number += 1
            continue
        start = number
        while is_row(number):
            number += 1
        end = number - 1
        grid = prose[start].lstrip().startswith("+")
        if end == start or not (grid or re.match(r"^\s*\|[\s:|+-]+\|?\s*$", prose[start + 1])):
            continue
        if not (TABLE_CAPTION_RE.match(nearby(end + 1, 1)) or TABLE_CAPTION_RE.match(nearby(start - 1, -1))):
            findings.append(
                _finding(
                    doc,
                    start,
                    0,
                    "quarto-tbl-caption",
                    "warning",
                    "markdown table has no caption",
                    ": caption text {#tbl-label}",
                )
            )
    return findings


def check_packages(doc: Document, config: dict, known: set[str]) -> list[Finding]:
    """First mention of a package is `{pkg}`; later mentions are plain text."""
    findings: list[Finding] = []
    settings = config.get("packages", {})
    ambiguous = set(settings.get("ambiguous", []))
    not_packages = set(settings.get("not_packages", []))
    known = (set(known) | set(settings.get("extra", []))) - not_packages
    if not known:
        return findings
    names = "|".join(re.escape(name) for name in sorted(known, key=len, reverse=True))
    bare_re = re.compile(rf"(?<![\w./{{`-])({names})(?![\w/-]|\.\w|::|\()(\s+packages?\b)?")
    ticked_re = re.compile(rf"(?<![`{{])`({names})`(?![`}}])\s+packages?\b")

    first_seen: dict[str, int] = {}
    for number, raw in doc.prose_lines():
        if raw.lstrip().startswith("#"):
            heading = True
        else:
            heading = False
        mentions = []  # (col, package, kind)
        for match in FORMATTED_PKG_RE.finditer(raw):
            name = match.group(1) or match.group(2) or match.group(3)
            if name not in not_packages:
                mentions.append((match.start(), name, "formatted"))
        formatted_spans = [m.span() for m in FORMATTED_PKG_RE.finditer(raw)]
        for match in ticked_re.finditer(raw):
            if not any(a <= match.start() < b for a, b in formatted_spans):
                mentions.append((match.start(), match.group(1), "code"))
        for match in bare_re.finditer(mask(raw)):
            if match.group(1) in ambiguous and not match.group(2):
                continue
            mentions.append((match.start(), match.group(1), "bare"))

        for col, name, kind in sorted(mentions):
            if heading:
                continue  # a heading is not where a package gets introduced
            if name not in first_seen:
                first_seen[name] = number
                if kind != "formatted":
                    findings.append(
                        _finding(
                            doc,
                            number,
                            col,
                            "quarto-pkg-first-mention",
                            "warning",
                            f"first mention of {name} in this chapter should be formatted as `{{{name}}}`",
                            f"`{{{name}}}`",
                        )
                    )
            elif kind != "bare":
                shown = f"`{{{name}}}`" if kind == "formatted" else f"`{name}`"
                findings.append(
                    _finding(
                        doc,
                        number,
                        col,
                        "quarto-pkg-repeat-format",
                        "warning",
                        f"{name} was introduced on line {first_seen[name]}; write it as plain text, not {shown}",
                        name,
                    )
                )
    return findings
