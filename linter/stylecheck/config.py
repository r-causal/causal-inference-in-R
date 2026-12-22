"""Load stylecheck.toml and locate the book."""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

LINTER_DIR = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG = LINTER_DIR / "stylecheck.toml"
DEFAULT_ALLOWLIST = LINTER_DIR / "allowlist.txt"


def load(path: Path | None = None) -> dict:
    with open(path or DEFAULT_CONFIG, "rb") as handle:
        return tomllib.load(handle)


def book_root(start: Path | None = None) -> Path:
    """The directory holding _quarto.yml, searching up from `start`."""
    here = (start or LINTER_DIR).resolve()
    for candidate in [here, *here.parents]:
        if (candidate / "_quarto.yml").exists():
            return candidate
    return LINTER_DIR.parent


def book_files(root: Path) -> list[Path]:
    """Every chapter and appendix listed in the book, in reading order."""
    files = sorted((root / "chapters").glob("*.qmd")) + sorted((root / "appendices").glob("*.qmd"))
    return [f for f in files if f.name != "00-setup.qmd" and not f.name.startswith("99-")]


def description_packages(root: Path) -> set[str]:
    description = root / "DESCRIPTION"
    if not description.exists():
        return set()
    packages: set[str] = set()
    field = None
    for line in description.read_text(encoding="utf-8").splitlines():
        match = re.match(r"^([A-Za-z@]+):\s*(.*)$", line)
        if match:
            field = match.group(1)
            line = match.group(2)
        if field in ("Imports", "Suggests", "Depends"):
            for item in line.split(","):
                name = re.sub(r"\(.*", "", item).strip()
                if name and name != "R":
                    packages.add(name)
    return packages
