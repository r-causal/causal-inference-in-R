"""The finding record shared by every check."""

from __future__ import annotations

from dataclasses import asdict, dataclass

SEVERITIES = ("info", "warning", "error")


@dataclass
class Finding:
    file: str
    line: int
    rule: str
    message: str
    severity: str = "warning"
    suggestion: str = ""
    col: int = 0
    source: str = "deterministic"
    excerpt: str = ""

    def to_dict(self) -> dict:
        return asdict(self)

    def sort_key(self):
        return (self.file, self.line, self.col, self.rule)
