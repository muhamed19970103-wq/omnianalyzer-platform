"""Pick the format, then read it. One door for the three statement formats."""

from __future__ import annotations

from pathlib import Path

from omni.bank.camt053 import read_camt053
from omni.bank.model import StatementError, StatementRead
from omni.bank.mt940 import read_mt940
from omni.bank.ofx import read_ofx

MAX_INLINE_TEXT = 4096

READERS = {"ofx": read_ofx, "mt940": read_mt940, "camt053": read_camt053}


def detect_format(text: str) -> str:
    """Name the statement format from its own structure, never from the file name.

    A portal happily hands out a ``.txt`` holding OFX, so the name proves
    nothing. The structure does: an OFX header, ISO 20022's ``BkToCstmrStmt``
    element, or MT940's ``:20:``/``:28C:`` tags.
    """
    head = text[:4000].upper()
    squashed = "".join(head.split())
    if "<OFX>" in head or "OFXHEADER" in head:
        return "ofx"
    if "BKTOCSTMRSTMT" in squashed:
        return "camt053"
    if ":28C:" in head or ":20:" in head:
        return "mt940"
    raise StatementError(
        "the file is not an OFX, MT940 or CAMT.053 statement",
        code="OMNI-BNK-001",
        context={"format": "unknown"},
    )


def read_statement(source: str | Path, *, format_hint: str = "") -> StatementRead:
    """Read a statement from text or from a path, in any of the three formats."""
    if isinstance(source, Path) or (
        isinstance(source, str)
        and "\n" not in source
        and len(source) < MAX_INLINE_TEXT
        and Path(source).is_file()
    ):
        text = Path(source).read_text(encoding="utf-8", errors="replace")
    else:
        text = str(source)
    name = format_hint or detect_format(text)
    reader = READERS.get(name)
    if reader is None:
        raise StatementError(
            f"unknown statement format {name!r}; expected one of {sorted(READERS)}",
            code="OMNI-BNK-001",
            context={"format": name},
        )
    return reader(text)
