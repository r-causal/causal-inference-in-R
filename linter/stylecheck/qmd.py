"""A small Quarto document model: prose lines, code chunks, and chunk options.

The parser is line based. It understands YAML front matter, fenced code
(executable ```{r} chunks and plain display fences), `#|` chunk options
(including multi-line YAML values), HTML comments, and display math. Line
numbers are 1-based and always refer to the original file.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

FENCE_RE = re.compile(r"^(\s*)(`{3,}|~{3,})\s*(.*)$")
EXEC_INFO_RE = re.compile(r"^\{\s*([A-Za-z0-9_.-]+)\s*[, ]?(.*)\}\s*$")
OPTION_RE = re.compile(r"^#\|\s?(.*)$")
KEY_RE = re.compile(r"^([A-Za-z][A-Za-z0-9_.-]*)\s*:\s*(.*)$")


@dataclass
class Chunk:
    lang: str
    executable: bool
    header_line: int
    code_start: int  # line number of the first line after the options
    code: list[str] = field(default_factory=list)
    options: dict[str, str] = field(default_factory=dict)
    option_lines: dict[str, int] = field(default_factory=dict)
    end_line: int = 0

    @property
    def label(self) -> str:
        return self.options.get("label", "")

    def flag(self, key: str, default: str = "") -> str:
        return self.options.get(key, default).strip().strip("\"'").lower()

    def is_false(self, key: str) -> bool:
        return self.flag(key) in ("false", "f", "no")

    def has(self, key: str) -> bool:
        return key in self.options


@dataclass
class Document:
    path: str
    lines: list[str]
    kinds: list[str]  # per line: prose, yaml, fence, option, code, comment, math
    chunks: list[Chunk]

    def prose_lines(self):
        """Yield (line_number, text) for prose lines."""
        for i, kind in enumerate(self.kinds):
            if kind == "prose":
                yield i + 1, self.lines[i]

    def captions(self):
        """Yield (line_number, text) for each fig-cap/tbl-cap option line."""
        for chunk in self.chunks:
            for key in ("fig-cap", "tbl-cap", "fig-subcap"):
                if key not in chunk.option_lines:
                    continue
                start = chunk.option_lines[key]
                n = start
                while n <= len(self.lines) and self.kinds[n - 1] == "option":
                    text = OPTION_RE.match(self.lines[n - 1]).group(1)
                    if n > start and KEY_RE.match(text) and not text.startswith(" "):
                        break
                    yield n, text
                    n += 1


def _unquote(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        return value[1:-1]
    return value


def _header_options(rest: str) -> dict[str, str]:
    """Parse knitr-style header options: ```{r label, echo=FALSE}."""
    options: dict[str, str] = {}
    for i, part in enumerate(p.strip() for p in rest.split(",")):
        if not part:
            continue
        if "=" in part:
            key, value = part.split("=", 1)
            key = key.strip().replace(".", "-")
            value = _unquote(value.strip())
            options[key] = {"TRUE": "true", "FALSE": "false", "T": "true", "F": "false"}.get(value, value)
        elif i == 0:
            options["label"] = part
    return options


def parse(path: str | Path, text: str | None = None) -> Document:
    path = str(path)
    if text is None:
        text = Path(path).read_text(encoding="utf-8")
    lines = text.split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    kinds = ["prose"] * len(lines)
    chunks: list[Chunk] = []

    i = 0
    n = len(lines)
    if n and lines[0].strip() == "---":
        kinds[0] = "yaml"
        i = 1
        while i < n and lines[i].strip() not in ("---", "..."):
            kinds[i] = "yaml"
            i += 1
        if i < n:
            kinds[i] = "yaml"
            i += 1

    in_comment = False
    in_math = False
    while i < n:
        line = lines[i]
        if in_comment:
            kinds[i] = "comment"
            if "-->" in line:
                in_comment = False
            i += 1
            continue
        if in_math:
            kinds[i] = "math"
            if line.strip().endswith("$$"):
                in_math = False
            i += 1
            continue

        fence = FENCE_RE.match(line)
        if fence:
            marker, info = fence.group(2), fence.group(3).strip()
            exec_match = EXEC_INFO_RE.match(info)
            if exec_match:
                lang = exec_match.group(1).lower()
                chunk = Chunk(lang, True, i + 1, i + 2, options=_header_options(exec_match.group(2)))
            else:
                lang = info.split()[0].lower() if info else ""
                chunk = Chunk(lang, False, i + 1, i + 2)
            kinds[i] = "fence"
            i += 1
            close = re.compile(r"^\s*" + re.escape(marker[0]) + "{" + str(len(marker)) + r",}\s*$")
            last_key = None
            in_options = chunk.executable
            while i < n and not close.match(lines[i]):
                option = OPTION_RE.match(lines[i]) if in_options else None
                if option:
                    kinds[i] = "option"
                    body = option.group(1)
                    key = KEY_RE.match(body)
                    knitr = re.match(r"^([A-Za-z][\w.-]*)\s*=\s*(.+)$", body)
                    if knitr and not key:
                        # knitr-style `#| echo = FALSE`
                        chunk.options.update(_header_options("," + body))
                        chunk.option_lines[knitr.group(1).replace(".", "-")] = i + 1
                    elif key and not body.startswith((" ", "\t")):
                        last_key = key.group(1)
                        value = key.group(2).strip()
                        if value in (">", "|", ">-", "|-", ">+", "|+"):
                            value = ""
                        chunk.options[last_key] = _unquote(value)
                        chunk.option_lines[last_key] = i + 1
                    elif last_key:
                        extra = _unquote(body.strip().lstrip("-").strip())
                        chunk.options[last_key] = (chunk.options[last_key] + " " + extra).strip()
                    chunk.code_start = i + 2
                else:
                    in_options = False
                    kinds[i] = "code"
                    chunk.code.append(lines[i])
                i += 1
            if i < n:
                kinds[i] = "fence"
            chunk.end_line = i + 1
            chunks.append(chunk)
            i += 1
            continue

        stripped = line.strip()
        if stripped.startswith("<!--") and "-->" not in stripped:
            kinds[i] = "comment"
            in_comment = True
        elif stripped.startswith("<!--") and stripped.endswith("-->"):
            kinds[i] = "comment"
        elif stripped.startswith("$$") and not (len(stripped) > 2 and stripped.endswith("$$")):
            kinds[i] = "math"
            in_math = True
        elif stripped.startswith("$$"):
            kinds[i] = "math"
        i += 1

    return Document(path, lines, kinds, chunks)


_MASKS = [
    re.compile(r"<!--.*?-->"),
    re.compile(r"\{\{<.*?>\}\}"),  # shortcodes
    re.compile(r"(`+)(?:(?!\1).)+\1"),  # inline code (and inline R)
    re.compile(r"(?<![\\$\w])\$(?!\s)(?:\\.|[^$\\])+?(?<!\s)\$(?!\d)"),  # inline math
    re.compile(r"(?<=\])\([^)\s]*\)"),  # link targets
    re.compile(r"<https?://[^>]+>|https?://[^\s)>\]]+"),  # bare URLs
    re.compile(r"\[\^[^\]]+\]"),  # footnote markers
    re.compile(r"\{[#.][^}]*\}"),  # attributes such as {#sec-x}
    re.compile(r"(?<![\w.])-?@[A-Za-z][\w:.-]*"),  # citations and cross-references
]


def mask(text: str) -> str:
    """Blank out code, math, URLs, and references, keeping column positions."""
    for pattern in _MASKS:
        text = pattern.sub(lambda m: " " * len(m.group(0)), text)
    return text


INLINE_MATH_RE = _MASKS[3]
