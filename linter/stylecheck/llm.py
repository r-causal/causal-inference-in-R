"""LLM-assisted checks for the rules that need judgment.

Each file is split into sections, and each section is sent with the rubric
in llm/rubric.md to a command-line model (`codex exec` or `claude -p`) that
must answer with JSON matching llm/schema.json. Answers are cached by
content, so rerunning on unchanged text costs nothing. A finding is kept
only if its quote can be found in the section, which also corrects line
numbers that are slightly off.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .config import LINTER_DIR
from .findings import Finding
from .prose import BOLD_RE
from .qmd import Document, mask
from .rules import LLM_RULES

RUBRIC = LINTER_DIR / "llm" / "rubric.md"
SCHEMA = LINTER_DIR / "llm" / "schema.json"
CACHE_DIR = LINTER_DIR / ".cache" / "llm"
BACKENDS = ("codex", "claude")
MAX_SECTION_LINES = 220
TIMEOUT = 900


def default_backend() -> str | None:
    for backend in BACKENDS:
        if shutil.which(backend):
            return backend
    return None


def sections(doc: Document, max_lines: int = MAX_SECTION_LINES) -> list[tuple[int, int]]:
    """Split a document into (first_line, last_line) ranges at headings."""
    total = len(doc.lines)
    if total == 0:
        return []
    starts = [1]
    for number, text in doc.prose_lines():
        if re.match(r"^#{1,3}\s", text) and number != 1:
            starts.append(number)
    # never start a section inside a chunk
    pieces = [(a, b - 1) for a, b in zip(starts, starts[1:] + [total + 1])]
    merged: list[tuple[int, int]] = []
    for start, end in pieces:
        if merged and (end - merged[-1][0] + 1) <= max_lines:
            merged[-1] = (merged[-1][0], end)
        else:
            merged.append((start, end))
    out: list[tuple[int, int]] = []
    for start, end in merged:
        while end - start + 1 > max_lines * 2:
            cut = start + max_lines
            while cut < end and doc.kinds[cut - 1] != "prose":
                cut += 1
            if cut >= end:
                break
            out.append((start, cut - 1))
            start = cut
        out.append((start, end))
    return out


def _bolded_before(doc: Document, line: int) -> list[str]:
    terms: list[str] = []
    for number, text in doc.prose_lines():
        if number >= line:
            break
        for match in BOLD_RE.finditer(mask(text)):
            term = match.group(1).strip()
            if len(term.split()) <= 6 and term.lower() not in (t.lower() for t in terms):
                terms.append(term)
    return terms


def build_prompt(doc: Document, start: int, end: int, rules: list[str], display_path: str) -> str:
    rubric = RUBRIC.read_text(encoding="utf-8")
    parts = [rubric]
    if set(rules) != set(LLM_RULES):
        parts.append("Check only these rules: " + ", ".join(f"`{r}`" for r in rules) + ".\n")
    bolded = _bolded_before(doc, start)
    if bolded:
        parts.append("Terms already bolded earlier in this chapter: " + "; ".join(bolded) + ".\n")
    numbered = "\n".join(f"{n}| {doc.lines[n - 1]}" for n in range(start, end + 1))
    parts.append(f"## Section: `{display_path}`, lines {start}-{end}\n\n{numbered}\n")
    return "\n".join(parts)


def _run_codex(prompt: str, model: str | None) -> dict:
    with tempfile.TemporaryDirectory(prefix="stylecheck-llm-") as tmp:
        answer = Path(tmp) / "answer.json"
        command = [
            "codex",
            "exec",
            "--sandbox",
            "read-only",
            "--skip-git-repo-check",
            "--ephemeral",
            "--color",
            "never",
            "--output-schema",
            str(SCHEMA),
            "--output-last-message",
            str(answer),
        ]
        if model:
            command += ["--model", model]
        command.append("-")
        result = subprocess.run(command, input=prompt, capture_output=True, text=True, cwd=tmp, timeout=TIMEOUT)
        if result.returncode != 0 or not answer.exists():
            raise RuntimeError(f"codex exec failed ({result.returncode}): {result.stderr[-2000:]}")
        return _parse_answer(answer.read_text(encoding="utf-8"))


def _run_claude(prompt: str, model: str | None) -> dict:
    command = ["claude", "-p", "--output-format", "json", "--json-schema", SCHEMA.read_text(encoding="utf-8")]
    if model:
        command += ["--model", model]
    with tempfile.TemporaryDirectory(prefix="stylecheck-llm-") as tmp:
        result = subprocess.run(command, input=prompt, capture_output=True, text=True, cwd=tmp, timeout=TIMEOUT)
    if result.returncode != 0:
        raise RuntimeError(f"claude -p failed ({result.returncode}): {result.stderr[-2000:]}")
    envelope = json.loads(result.stdout)
    if isinstance(envelope, dict) and isinstance(envelope.get("structured_output"), dict):
        return envelope["structured_output"]
    if isinstance(envelope, dict) and "findings" in envelope:
        return envelope
    return _parse_answer(envelope.get("result", "") if isinstance(envelope, dict) else "")


def _parse_answer(text: str) -> dict:
    text = text.strip()
    fenced = re.search(r"```(?:json)?\s*(\{.*\})\s*```", text, re.S)
    if fenced:
        text = fenced.group(1)
    elif not text.startswith("{"):
        brace = re.search(r"\{.*\}", text, re.S)
        text = brace.group(0) if brace else text
    answer = json.loads(text)
    if not isinstance(answer, dict) or not isinstance(answer.get("findings"), list):
        raise ValueError("answer has no `findings` list")
    return answer


RUNNERS = {"codex": _run_codex, "claude": _run_claude}


def _normalize(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().strip("\"'`*_.,;:").lower()


def locate(doc: Document, start: int, end: int, line: int, quote: str) -> int | None:
    """The line in [start, end] that holds `quote`, nearest to `line`."""
    needle = _normalize(quote)
    if not needle:
        return line if start <= line <= end else None
    hits = [n for n in range(start, end + 1) if needle in _normalize(doc.lines[n - 1])]
    if not hits:
        # the quote may span a line break
        for n in range(start, end):
            if needle in _normalize(doc.lines[n - 1] + " " + doc.lines[n]):
                hits.append(n)
    if not hits:
        return None
    return min(hits, key=lambda n: abs(n - line))


def check_section(
    doc: Document,
    start: int,
    end: int,
    rules: list[str],
    backend: str,
    model: str | None,
    use_cache: bool,
    display_path: str,
) -> list[Finding]:
    prompt = build_prompt(doc, start, end, rules, display_path)
    key = hashlib.sha256(f"{backend}\n{model}\n{prompt}".encode()).hexdigest()
    cached = CACHE_DIR / f"{key}.json"
    if use_cache and cached.exists():
        answer = json.loads(cached.read_text(encoding="utf-8"))
    else:
        answer = RUNNERS[backend](prompt, model)
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        cached.write_text(json.dumps(answer, indent=2, ensure_ascii=False), encoding="utf-8")

    findings: list[Finding] = []
    for item in answer.get("findings", []):
        rule = item.get("rule", "")
        if rule not in rules:
            continue
        try:
            reported = int(item.get("line", 0))
        except (TypeError, ValueError):
            continue
        line = locate(doc, start, end, reported, str(item.get("quote", "")))
        if line is None:
            continue  # the quoted text is not in this section
        confidence = item.get("confidence", "medium")
        findings.append(
            Finding(
                doc.path,
                line,
                rule,
                f"{str(item.get('message', '')).strip()} ({confidence} confidence)",
                "info",
                str(item.get("suggestion", "")).strip(),
                source="llm",
                excerpt=doc.lines[line - 1].strip(),
            )
        )
    return findings


def check(
    docs: list[Document],
    display: dict[str, str],
    rules: list[str] | None = None,
    backend: str | None = None,
    model: str | None = None,
    jobs: int = 4,
    use_cache: bool = True,
) -> list[Finding]:
    backend = backend or default_backend()
    if backend not in RUNNERS:
        raise RuntimeError("no LLM command found; install `codex` or `claude`, or pass --llm-backend")
    if not shutil.which(backend):
        raise RuntimeError(f"`{backend}` was not found on PATH")
    rules = rules or LLM_RULES
    tasks = [(doc, start, end) for doc in docs for start, end in sections(doc)]
    findings: list[Finding] = []

    def run(task):
        doc, start, end = task
        try:
            return check_section(doc, start, end, rules, backend, model, use_cache, display[doc.path])
        except Exception as error:  # one failed section should not lose the rest
            print(f"llm: {display[doc.path]}:{start}-{end} failed: {error}", file=sys.stderr)
            return []

    with ThreadPoolExecutor(max_workers=max(1, jobs)) as pool:
        for index, result in enumerate(pool.map(run, tasks), start=1):
            doc, start, end = tasks[index - 1]
            print(f"llm: [{index}/{len(tasks)}] {display[doc.path]}:{start}-{end}", file=sys.stderr)
            findings.extend(result)
    return findings
