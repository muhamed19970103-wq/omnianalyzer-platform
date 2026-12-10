"""Refuse a hard-coded colour or pixel size inside the UI package's code.

A note is allowed to quote the numbers the code must not carry: a comment that
says a row is 26px tall documents why a token exists, and rewriting the note to
dodge the scan would leave the rule weaker than it looks. So the scan reads the
module the way the interpreter does and looks only at what is left once the
comments and the docstrings are gone.
"""

from __future__ import annotations

import ast
import io
import re
import tokenize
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

__all__ = ["ALLOWED", "find_hardcoded", "notes", "scan"]


#: Tokens that are not code: a note is allowed to quote the numbers the code must
#: not carry, so the scan reads the module the way the interpreter does and looks
#: only at what is left once these are gone.
NOT_CODE = {
    tokenize.COMMENT,
    tokenize.NL,
    tokenize.NEWLINE,
    tokenize.INDENT,
    tokenize.DEDENT,
    tokenize.ENCODING,
    tokenize.ENDMARKER,
}


def notes(source: str) -> set[int]:
    """Every line a module, class or function docstring occupies."""
    covered: set[int] = set()
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        body = node.body
        if not body:
            continue
        first = body[0]
        if (
            isinstance(first, ast.Expr)
            and isinstance(first.value, ast.Constant)
            and isinstance(first.value.value, str)
        ):
            end = getattr(first, "end_lineno", None) or first.lineno
            covered.update(range(first.lineno, end + 1))
    return covered


def scan(path: Path) -> list[str]:
    """Every hex colour or px size in one file's code, with its line number."""
    source = path.read_text(encoding="utf-8")
    lines = source.splitlines()
    written = notes(source)
    found: list[str] = []
    for token in tokenize.generate_tokens(io.StringIO(source).readline):
        if token.type in NOT_CODE or token.start[0] in written:
            continue
        if HEX.search(token.string) or PX.search(token.string):
            number = token.start[0]
            entry = f"{path.name}:{number}: {lines[number - 1].strip()}"
            if entry not in found:
                found.append(entry)
    return found


def find_hardcoded() -> list[str]:
    """Scan every UI module except the token files themselves."""
    offenders: list[str] = []
    for path in sorted(UI.rglob("*.py")):
        if path in ALLOWED or path.parent == UI / "tokens":
            continue
        offenders.extend(scan(path))
    return offenders
