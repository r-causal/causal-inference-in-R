"""Run the parse-based R checks (r/code_rules.R) over a document's chunks."""

from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path

from .config import LINTER_DIR
from .findings import Finding
from .qmd import Document

SCRIPT = LINTER_DIR / "r" / "code_rules.R"
COLUMNS = [
    "file",
    "code_path",
    "header_line",
    "code_start",
    "executable",
    "evaluated",
    "included",
    "echo_false_line",
    "code_fold",
    "fig_cap",
    "tbl_cap",
    "label",
]


def available() -> bool:
    return shutil.which("Rscript") is not None


def _settings(config: dict) -> dict[str, str]:
    captions = config.get("captions", {})
    return {
        "proper_nouns": ",".join(config.get("comments", {}).get("proper_nouns", [])),
        "echo_exempt": ",".join(config.get("echo", {}).get("exempt_functions", [])),
        "logical_name_pattern": config.get("explicit_test", {}).get("logical_name_pattern", "^$"),
        "figure_functions": captions.get("figure_functions", "^$"),
        "table_functions": captions.get("table_functions", "^$"),
    }


def check(docs: list[Document], config: dict) -> list[Finding]:
    """Check every R chunk in `docs` with one Rscript call."""
    if not available():
        raise RuntimeError("Rscript was not found; install R or pass --no-r")
    with tempfile.TemporaryDirectory(prefix="stylecheck-") as tmp:
        tmp_path = Path(tmp)
        rows = []
        for doc_index, doc in enumerate(docs):
            for chunk_index, chunk in enumerate(doc.chunks):
                if chunk.lang != "r":
                    continue
                code_path = tmp_path / f"{doc_index}-{chunk_index}.R"
                code_path.write_text("\n".join(chunk.code) + "\n", encoding="utf-8")
                echo_line = chunk.option_lines.get("echo", chunk.header_line) if chunk.is_false("echo") else 0
                rows.append(
                    [
                        doc.path,
                        str(code_path),
                        chunk.header_line,
                        chunk.code_start,
                        int(chunk.executable),
                        int(not chunk.is_false("eval")),
                        int(not chunk.is_false("include")),
                        echo_line,
                        int(chunk.has("code-fold") and not chunk.is_false("code-fold")),
                        int(chunk.has("fig-cap")),
                        int(chunk.has("tbl-cap")),
                        chunk.label or "-",
                    ]
                )
        if not rows:
            return []
        manifest = tmp_path / "manifest.tsv"
        manifest.write_text(
            "\n".join("\t".join(str(v) for v in row) for row in [COLUMNS, *rows]) + "\n", encoding="utf-8"
        )
        settings = tmp_path / "settings.tsv"
        settings.write_text("".join(f"{k}\t{v}\n" for k, v in _settings(config).items()), encoding="utf-8")
        output = tmp_path / "findings.tsv"
        result = subprocess.run(
            ["Rscript", "--vanilla", str(SCRIPT), str(manifest), str(settings), str(output)],
            capture_output=True,
            text=True,
        )
        if result.returncode != 0:
            raise RuntimeError(f"R checks failed:\n{result.stderr}")
        lines_by_file = {doc.path: doc.lines for doc in docs}
        findings = []
        for row in output.read_text(encoding="utf-8").splitlines():
            file, line, col, rule, severity, message, suggestion = (row.split("\t") + [""] * 7)[:7]
            line = int(line)
            source = lines_by_file[file]
            findings.append(
                Finding(
                    file,
                    line,
                    rule,
                    message,
                    severity,
                    suggestion.replace("\\n", "\n"),
                    int(col),
                    excerpt=source[line - 1].strip() if 0 < line <= len(source) else "",
                )
            )
        return findings
