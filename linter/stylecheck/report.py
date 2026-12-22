"""Render findings for the terminal, as JSON, and as markdown."""

from __future__ import annotations

import json
from collections import Counter, defaultdict

from .findings import Finding
from .rules import RULES, describe

COLORS = {"error": "\033[31m", "warning": "\033[33m", "info": "\033[36m"}
RESET = "\033[0m"
DIM = "\033[2m"


def summary_counts(findings: list[Finding]) -> list[tuple[str, int]]:
    return sorted(Counter(f.rule for f in findings).items(), key=lambda item: (-item[1], item[0]))


def text(findings: list[Finding], suppressed: int = 0, color: bool = False) -> str:
    out: list[str] = []
    by_file: dict[str, list[Finding]] = defaultdict(list)
    for finding in findings:
        by_file[finding.file].append(finding)
    for file in sorted(by_file):
        out.append(file)
        for f in sorted(by_file[file], key=Finding.sort_key):
            severity = f"{COLORS[f.severity]}{f.severity}{RESET}" if color else f.severity
            out.append(f"  {f.file}:{f.line}:{f.col or 1}: {severity} [{f.rule}] {f.message}")
            if f.suggestion:
                suggestion = f.suggestion.replace("\n", " / ")
                out.append(f"      {DIM if color else ''}fix: {suggestion}{RESET if color else ''}")
        out.append("")
    if findings:
        out.append("Findings by rule")
        width = max(len(rule) for rule, _ in summary_counts(findings))
        for rule, count in summary_counts(findings):
            out.append(f"  {rule.ljust(width)}  {count}")
        out.append("")
    levels = Counter(f.severity for f in findings)
    parts = [f"{levels[s]} {s}" for s in ("error", "warning", "info") if levels[s]]
    total = f"{len(findings)} finding{'s' if len(findings) != 1 else ''}"
    if parts:
        total += f" ({', '.join(parts)})"
    out.append(f"{total} in {len(by_file)} file{'s' if len(by_file) != 1 else ''}; {suppressed} suppressed")
    return "\n".join(out)


def as_json(findings: list[Finding], suppressed: int = 0, files_checked: int = 0) -> str:
    payload = {
        "summary": {
            "findings": len(findings),
            "suppressed": suppressed,
            "files_checked": files_checked,
            "by_rule": dict(summary_counts(findings)),
            "by_severity": dict(Counter(f.severity for f in findings)),
        },
        "findings": [f.to_dict() for f in sorted(findings, key=Finding.sort_key)],
    }
    return json.dumps(payload, indent=2, ensure_ascii=False)


def _cell(value: str) -> str:
    return value.replace("|", "\\|").replace("\n", "<br>")


def markdown(findings: list[Finding], suppressed: int = 0, files_checked: int = 0, title: str = "Style check") -> str:
    out = [f"# {title}", ""]
    levels = Counter(f.severity for f in findings)
    out.append(
        f"{len(findings)} findings in {len({f.file for f in findings})} of {files_checked} files checked "
        f"({levels['error']} error, {levels['warning']} warning, {levels['info']} info); {suppressed} suppressed."
    )
    out += ["", "## Findings by rule", "", "| Rule | Kind | Severity | Count | What it checks |", "|---|---|---|---:|---|"]
    by_rule: dict[str, list[Finding]] = defaultdict(list)
    for finding in findings:
        by_rule[finding.rule].append(finding)
    order = [rule for rule, _ in summary_counts(findings)]
    for rule in order:
        kind = RULES.get(rule, ("panache" if rule.startswith("panache-") else "", "", ""))[0]
        severity = by_rule[rule][0].severity
        out.append(f"| [`{rule}`](#{rule}) | {kind} | {severity} | {len(by_rule[rule])} | {_cell(describe(rule))} |")

    out += ["", "## Findings by file", "", "| File | Count |", "|---|---:|"]
    for file, count in sorted(Counter(f.file for f in findings).items()):
        out.append(f"| `{file}` | {count} |")

    for rule in order:
        items = sorted(by_rule[rule], key=Finding.sort_key)
        out += ["", f"## {rule}", "", f"{describe(rule)} {len(items)} finding{'s' if len(items) != 1 else ''}.", ""]
        out += ["| Location | Message | Suggested fix |", "|---|---|---|"]
        for f in items:
            suggestion = f"`{_cell(f.suggestion)}`" if f.suggestion and f.source != "llm" else _cell(f.suggestion)
            out.append(f"| `{f.file}:{f.line}` | {_cell(f.message)} | {suggestion} |")
    out.append("")
    return "\n".join(out)
