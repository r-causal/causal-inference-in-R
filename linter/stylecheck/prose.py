"""Deterministic checks on prose, headings, captions, and math."""

from __future__ import annotations

import re

from .findings import Finding
from .qmd import INLINE_MATH_RE, Document, mask


def _keep_case(original: str, replacement: str) -> str:
    return replacement.capitalize() if original[:1].isupper() else replacement


def _weighting(match: re.Match) -> str:
    return _keep_case(match.group(0), f"{match.group(1).lower()}weight{match.group(2) or ''}")


def _title(match: re.Match) -> str:
    return " ".join(word.capitalize() for word in match.group(0).split())


# (rule, severity, pattern, message, suggestion builder or None)
SIMPLE_RULES = [
    (
        "prose-casual",
        "info",
        re.compile(r"\bcasual(?:ly)?\b", re.I),
        'found "{0}"; check that it is not a typo for "causal"',
        None,
    ),
    (
        "prose-data-frame",
        "warning",
        re.compile(r"\bdata-?frames?\b", re.I),
        'write "data frame" with a space',
        lambda m: _keep_case(m.group(0), "data frame" + ("s" if m.group(0).lower().endswith("s") else "")),
    ),
    (
        "prose-data-set",
        "warning",
        re.compile(r"\bdata-?sets?\b", re.I),
        'write "data set" with a space',
        lambda m: _keep_case(m.group(0), "data set" + ("s" if m.group(0).lower().endswith("s") else "")),
    ),
    (
        "prose-weighting-compound",
        "warning",
        re.compile(r"(?<!end )(?<!ends )(?<!ended )(?<!ending )\b(up|down)[- ]weight(s|ed|ing)?\b(?!-)", re.I),
        'write "{0}" as one word',
        _weighting,
    ),
    (
        "prose-multivalued",
        "warning",
        re.compile(r"\bmulti[- ]valued\b", re.I),
        'write "multivalued" as one word',
        lambda m: _keep_case(m.group(0), "multivalued"),
    ),
    (
        "prose-time-format",
        "warning",
        re.compile(r"\b(\d{1,2}(?::\d{2})?)(?:\s?(am|pm|a\.m\.|p\.m\.)(?![\w])|(AM|PM)\b)"),
        'write times like "9 AM", not "{0}"',
        lambda m: f"{m.group(1)} {(m.group(2) or m.group(3)).replace('.', '').upper()}",
    ),
    (
        "prose-prior-reference",
        "info",
        re.compile(
            r"\b(?:(?:as|like) (?:we|we've|you|you've) (?:saw|seen|discussed|mentioned|covered|learned|described|noted)"
            r"|(?:we|we'll|we will|as we'll) (?:discuss|cover|see|return to|revisit|explore|talk about)\b[^.]{0,60}?\b(?:later|in a later|in a future|in an upcoming|in the next|soon)"
            r"|(?:in|from) (?:the|a|an) (?:previous|last|next|prior|earlier|later|following|upcoming|future) (?:chapter|section)s?"
            r"|(?:earlier|later|elsewhere) in (?:this|the) (?:book|chapter)"
            r"|\b(?:Chapter|Section|Figure|Table) \d+(?:\.\d+)*)",
            re.I,
        ),
        'prose points elsewhere in the book ("{0}"); prefer a cross-reference',
        None,
    ),
]

EMH_RE = re.compile(r"\bextra magic (?:hours?|mornings?|evenings?)\b", re.I)
PO_SUPERSCRIPT_RE = re.compile(
    r"(?<![\\\w])[A-Z]\^\{?\s*(?:[ax01]|[ax]\s*=\s*[\w\\*']+)\s*\}?(?![\w^])"
    r"|(?<![\\\w])[A-Z]_\{\s*[ax]\s*=\s*[\w\\*']+\s*\}"
)
BOLD_RE = re.compile(r"(?<![*\w])\*\*(?=\S)(.+?)(?<=\S)\*\*(?![*\w])")
XREF_RE = re.compile(r"@(?:sec|fig|tbl|eq|lst|exr|thm)-")


def _finding(doc, line, col, rule, severity, message, suggestion=""):
    return Finding(doc.path, line, rule, message, severity, suggestion, col + 1, excerpt=doc.lines[line - 1].strip())


def check(doc: Document, config: dict) -> list[Finding]:
    findings: list[Finding] = []
    text_lines = list(doc.prose_lines()) + list(doc.captions())
    text_lines.sort()

    for number, raw in text_lines:
        text = mask(raw)
        for rule, severity, pattern, message, suggest in SIMPLE_RULES:
            if rule == "prose-prior-reference" and XREF_RE.search(raw):
                continue
            for match in pattern.finditer(text):
                suggestion = suggest(match) if suggest else ""
                findings.append(
                    _finding(doc, number, match.start(), rule, severity, message.format(match.group(0)), suggestion)
                )
        for match in EMH_RE.finditer(text):
            if match.group(0) != _title(match):
                findings.append(
                    _finding(
                        doc,
                        number,
                        match.start(),
                        "prose-emh-case",
                        "warning",
                        f'capitalize "{match.group(0)}" as a proper noun',
                        _title(match),
                    )
                )

    # potential outcome notation inside math
    for number, kind in enumerate(doc.kinds, start=1):
        raw = doc.lines[number - 1]
        if kind == "math":
            spans = [(0, raw)]
        elif kind == "prose":
            spans = [(m.start(), m.group(0)) for m in INLINE_MATH_RE.finditer(re.sub(r"`[^`]*`", lambda m: " " * len(m.group(0)), raw))]
        else:
            continue
        for offset, span in spans:
            for match in PO_SUPERSCRIPT_RE.finditer(span):
                if re.match(r"R\^\{?2", match.group(0)):
                    continue
                findings.append(
                    _finding(
                        doc,
                        number,
                        offset + match.start(),
                        "math-po-notation",
                        "info",
                        f'"{match.group(0)}" looks like superscript or subscript potential outcome notation; '
                        "use the functional style, e.g. Y(1)",
                    )
                )

    # a term is bolded as a definition only once per chapter
    seen: dict[str, int] = {}
    for number, raw in doc.prose_lines():
        text = mask(raw)
        for match in BOLD_RE.finditer(text):
            term = re.sub(r"\s+", " ", match.group(1).strip().lower())
            term = re.sub(r"[.,:;]$", "", term)
            if len(term.split()) > 6 or not re.search(r"[a-z]", term):
                continue
            key = re.sub(r"(?<=\w{3})s$", "", term)
            if key in seen:
                findings.append(
                    _finding(
                        doc,
                        number,
                        match.start(),
                        "prose-bold-repeat",
                        "info",
                        f'"{match.group(1)}" is already bold on line {seen[key]}; bold a defined term once',
                        match.group(1),
                    )
                )
            else:
                seen[key] = number
    return findings
