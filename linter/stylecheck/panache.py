"""Fold `panache lint` and `panache format --check` into the report.

panache checks each file on its own, so it reports cross-references whose
target Quarto resolves at render time: targets in another chapter,
subfigures (`@fig-x-1`), and table-caption labels (`: text {#tbl-x}`).
Those reports are dropped here by checking each label against every label
defined anywhere in the book.
"""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

from .findings import Finding
from .qmd import Document, parse

LINT_RE = re.compile(r"^(.*?):(\d+):(\d+): (\w+)\[([\w-]+)\]: (.*)$")
DIFF_RE = re.compile(r"^Diff in (.*?):(\d+):\s*$")
LABEL_RE = re.compile(r"\{[^}]*#([A-Za-z][\w:.-]*)[^}]*\}")
MISSING_LABEL_RE = re.compile(r"'@([^']+)'")


def available() -> bool:
    return shutil.which("panache") is not None


def book_labels(docs: list[Document]) -> set[str]:
    labels: set[str] = set()
    for doc in docs:
        for chunk in doc.chunks:
            if chunk.label:
                labels.add(chunk.label)
        for line in doc.lines:
            labels.update(LABEL_RE.findall(line))
    return labels


def _resolves(label: str, labels: set[str]) -> bool:
    return label in labels or re.sub(r"-\d+$", "", label) in labels


def check(paths: list[str], label_docs: list[Document], cwd: Path, ignore: list[str] | None = None) -> list[Finding]:
    if not available():
        raise RuntimeError("panache was not found; install it or pass --no-panache")
    labels = book_labels(label_docs)
    findings: list[Finding] = []
    by_path = {str(Path(p).resolve()): p for p in paths}

    def original(path: str) -> str:
        return by_path.get(str((cwd / path).resolve()), path)

    lint = subprocess.run(
        ["panache", "lint", "--message-format", "short", *paths], capture_output=True, text=True, cwd=cwd
    )
    for line in lint.stdout.splitlines():
        match = LINT_RE.match(line)
        if not match:
            continue
        path, number, col, severity, rule, message = match.groups()
        if rule in (ignore or []):
            continue
        if rule == "undefined-reference-label":
            label = MISSING_LABEL_RE.search(message)
            if label and _resolves(label.group(1), labels):
                continue
        findings.append(
            Finding(
                original(path),
                int(number),
                f"panache-{rule}",
                message,
                "error" if severity == "error" else "warning",
                col=int(col),
                source="panache",
            )
        )

    fmt = subprocess.run(["panache", "format", "--check", *paths], capture_output=True, text=True, cwd=cwd)
    for line in fmt.stdout.splitlines():
        match = DIFF_RE.match(line)
        if match:
            findings.append(
                Finding(
                    original(match.group(1)),
                    int(match.group(2)),
                    "panache-format",
                    "not formatted the way `panache format` writes it",
                    "warning",
                    f"panache format {match.group(1)}",
                    source="panache",
                )
            )
    return findings


def label_documents(root: Path) -> list[Document]:
    files = sorted((root / "chapters").glob("*.qmd")) + sorted((root / "appendices").glob("*.qmd"))
    files += sorted(root.glob("*.qmd"))
    return [parse(f) for f in files]
