"""Refuse a hard-coded colour or pixel size inside the UI package."""

from __future__ import annotations

import re
from pathlib import Path

UI = Path(__file__).parent
# theme.py owns the stylesheet template: it is the one place tokens become QSS.
ALLOWED = {
    UI / "tokens.py",
    UI / "token_lint.py",
    UI / "theme.py",
    UI / "tokens",
    UI / "components" / "qss.py",
    # a white-label build's accent rules: one QSS template, the same 2px focus
    # ring theme.py carries, and the accent arrives as a placeholder.
    UI / "brand.py",
    UI / "components" / "base.py",
}
HEX = re.compile(r"#[0-9A-Fa-f]{6}\b")
PX = re.compile(r"\b\d+px\b")

__all__ = ["ALLOWED", "find_hardcoded", "scan"]


def scan(path: Path) -> list[str]:
    """Every hex colour or px size in one file, with its line number."""
    found: list[str] = []
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if HEX.search(line) or PX.search(line):
            found.append(f"{path.name}:{number}: {line.strip()}")
    return found


def find_hardcoded() -> list[str]:
    """Scan every UI module except the token files themselves."""
    offenders: list[str] = []
    for path in sorted(UI.rglob("*.py")):
        if path in ALLOWED or path.parent == UI / "tokens":
            continue
        offenders.extend(scan(path))
    return offenders
