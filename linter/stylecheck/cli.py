"""Command line entry point."""

from __future__ import annotations

import argparse
import sys
from fnmatch import fnmatch
from pathlib import Path

from . import config as cfg
from . import llm, panache, prose, quarto, rcode, report
from .findings import SEVERITIES, Finding
from .qmd import parse
from .rules import LLM_RULES, RULES
from .suppress import Allowlist, InlineSuppressions


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="stylecheck",
        description="Check the book against its style guide (issue #309).",
    )
    parser.add_argument("paths", nargs="*", help=".qmd files or directories (default: every chapter and appendix)")
    parser.add_argument("--select", action="append", default=[], metavar="RULE", help="only these rules (globs allowed)")
    parser.add_argument("--ignore", action="append", default=[], metavar="RULE", help="skip these rules (globs allowed)")
    parser.add_argument("--severity", choices=SEVERITIES, default="info", help="lowest severity to report")
    parser.add_argument("--fail-on", choices=(*SEVERITIES, "never"), default="warning", help="exit 1 at this severity")
    parser.add_argument("--format", choices=("text", "json", "markdown"), default="text", help="what to print")
    parser.add_argument("--json", metavar="PATH", help="also write a JSON report")
    parser.add_argument("--markdown", metavar="PATH", help="also write a markdown report")
    parser.add_argument("--title", default="Style check", help="title of the markdown report")
    parser.add_argument("--allowlist", metavar="PATH", help=f"allowlist file (default: {cfg.DEFAULT_ALLOWLIST.name})")
    parser.add_argument("--no-allowlist", action="store_true", help="ignore the allowlist and inline directives")
    parser.add_argument("--config", metavar="PATH", help="configuration file (default: stylecheck.toml)")
    parser.add_argument("--no-r", action="store_true", help="skip the checks that need Rscript")
    parser.add_argument("--no-panache", action="store_true", help="skip panache lint and format")
    parser.add_argument("--llm", action="store_true", help="also run the LLM-assisted checks (slow, costs money)")
    parser.add_argument("--llm-only", action="store_true", help="run only the LLM-assisted checks")
    parser.add_argument("--llm-backend", choices=llm.BACKENDS, help="command to call (default: first one installed)")
    parser.add_argument("--llm-model", metavar="MODEL", help="model name passed to the backend")
    parser.add_argument("--llm-rules", action="append", default=[], metavar="RULE", help="only these llm-* rules")
    parser.add_argument("--llm-jobs", type=int, default=4, help="sections to check at once")
    parser.add_argument("--no-llm-cache", action="store_true", help="ask again even if the answer is cached")
    parser.add_argument("--list-rules", action="store_true", help="print every rule and exit")
    return parser


def resolve_paths(paths: list[str], root: Path) -> list[Path]:
    if not paths:
        return cfg.book_files(root)
    out: list[Path] = []
    for raw in paths:
        path = Path(raw)
        if not path.exists() and (root / raw).exists():
            path = root / raw
        if path.is_dir():
            out.extend(sorted(path.glob("*.qmd")))
        elif path.exists():
            out.append(path)
        else:
            raise SystemExit(f"stylecheck: no such file: {raw}")
    return out


def wanted(rule: str, select: list[str], ignore: list[str]) -> bool:
    if select and not any(fnmatch(rule, pattern) for pattern in select):
        return False
    return not any(fnmatch(rule, pattern) for pattern in ignore)


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.list_rules:
        width = max(len(rule) for rule in RULES)
        for rule, (kind, severity, description) in RULES.items():
            print(f"{rule.ljust(width)}  {kind:8} {severity:8} {description}")
        return 0

    config = cfg.load(Path(args.config) if args.config else None)
    start = Path(args.paths[0]).resolve() if args.paths and Path(args.paths[0]).exists() else None
    root = cfg.book_root(start if start is None or start.is_dir() else start.parent)
    files = resolve_paths(args.paths, root)
    if not files:
        print("stylecheck: no .qmd files to check", file=sys.stderr)
        return 2

    def display(path: Path) -> str:
        try:
            return str(path.resolve().relative_to(root.resolve()))
        except ValueError:
            return str(path)

    files = [path.resolve() for path in files]
    docs = [parse(path) for path in files]
    shown = {doc.path: display(Path(doc.path)) for doc in docs}
    book = panache.label_documents(root)
    findings: list[Finding] = []
    notes: list[str] = []
    run_llm = args.llm or args.llm_only

    if not args.llm_only:
        known = cfg.description_packages(root)
        for doc in [*book, *docs]:
            known |= quarto.used_packages(doc)
        for doc in docs:
            findings += prose.check(doc, config)
            findings += quarto.check_captions(doc, config)
            findings += quarto.check_packages(doc, config, known)
        if args.no_r:
            notes.append("R code checks skipped (--no-r)")
        elif not rcode.available():
            notes.append("R code checks skipped: Rscript not found")
        else:
            findings += rcode.check(docs, config)
        if args.no_panache:
            notes.append("panache skipped (--no-panache)")
        elif not panache.available():
            notes.append("panache skipped: panache not found")
        else:
            findings += panache.check(
                [doc.path for doc in docs], [*book, *docs], root, config.get("panache", {}).get("ignore", [])
            )

    if run_llm:
        rules = [r for r in LLM_RULES if not args.llm_rules or any(fnmatch(r, p) for p in args.llm_rules)]
        findings += llm.check(
            docs,
            shown,
            rules=rules,
            backend=args.llm_backend,
            model=args.llm_model,
            jobs=args.llm_jobs,
            use_cache=not args.no_llm_cache,
        )

    # filter, suppress, and relabel paths
    minimum = SEVERITIES.index(args.severity)
    allowlist = Allowlist(None if args.no_allowlist else Path(args.allowlist) if args.allowlist else cfg.DEFAULT_ALLOWLIST)
    inline = {doc.path: InlineSuppressions(doc.lines) for doc in docs}
    lines = {doc.path: doc.lines for doc in docs}
    kept: list[Finding] = []
    suppressed = 0
    seen = set()
    for finding in findings:
        if not wanted(finding.rule, args.select, args.ignore):
            continue
        if SEVERITIES.index(finding.severity) < minimum:
            continue
        key = (finding.file, finding.line, finding.col, finding.rule, finding.message)
        if key in seen:
            continue
        seen.add(key)
        source = lines.get(finding.file, [])
        if not finding.excerpt and 0 < finding.line <= len(source):
            finding.excerpt = source[finding.line - 1].strip()
        relative = shown.get(finding.file, finding.file)
        if not args.no_allowlist and (
            (finding.file in inline and inline[finding.file].suppressed(finding))
            or allowlist.suppressed(finding, relative)
        ):
            suppressed += 1
            continue
        finding.file = relative
        kept.append(finding)
    kept.sort(key=Finding.sort_key)

    if args.json:
        Path(args.json).write_text(report.as_json(kept, suppressed, len(docs)) + "\n", encoding="utf-8")
    if args.markdown:
        Path(args.markdown).write_text(report.markdown(kept, suppressed, len(docs), args.title), encoding="utf-8")
    if args.format == "json":
        print(report.as_json(kept, suppressed, len(docs)))
    elif args.format == "markdown":
        print(report.markdown(kept, suppressed, len(docs), args.title))
    else:
        print(report.text(kept, suppressed, color=sys.stdout.isatty()))
    for note in notes:
        print(f"note: {note}", file=sys.stderr)
    if not args.paths and not args.no_allowlist:
        for entry in allowlist.unused():
            print(f"note: unused allowlist entry: {entry.rule} {entry.path} {entry.text}".rstrip(), file=sys.stderr)

    if args.fail_on == "never":
        return 0
    threshold = SEVERITIES.index(args.fail_on)
    return 1 if any(SEVERITIES.index(f.severity) >= threshold for f in kept) else 0
