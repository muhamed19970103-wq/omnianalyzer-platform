"""Arabic text from a Windows export reads the same however it was written.

A CSV out of an old Egyptian accounting package is Windows-1256, not UTF-8. Read as
UTF-8 it does not raise: every Arabic letter becomes a replacement character and the
user concludes the program breaks Arabic. These tests pin the measured behaviour: the
same content in three encodings gives the same text, the screen says which encoding it
used, and a chosen encoding that cannot read the file loads with a warning naming the
share of broken bytes and the encoding that would read it.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from omni.imports import ImportRequest, preview

ARABIC_ROWS = (
    ("أحمد محمود", 12000),
    ("شركة النيل للتوريدات", 4500),
)
TEXT = "الاسم,المبلغ\n" + "".join(f"{name},{amount}\n" for name, amount in ARABIC_ROWS)


@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig", "cp1256"])
def test_the_same_arabic_reads_identically_in_three_encodings(
    tmp_path: Path, encoding: str
) -> None:
    """utf-8, utf-8 with a BOM and cp1256 must all produce the same cells."""
    target = tmp_path / f"data_{encoding}.csv"
    target.write_bytes(TEXT.encode(encoding))

    result = preview(ImportRequest(target, "t"))

    assert tuple(tuple(row) for row in result.rows) == ARABIC_ROWS


@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig", "cp1256"])
def test_the_screen_says_which_encoding_it_used(tmp_path: Path, encoding: str) -> None:
    """One line the user can act on if the guess is wrong."""
    target = tmp_path / f"noted_{encoding}.csv"
    target.write_bytes(TEXT.encode(encoding))

    result = preview(ImportRequest(target, "t"))

    assert any("الترميز" in note and encoding in note for note in result.notes), result.notes


def test_a_chosen_encoding_that_cannot_read_the_file_loads_with_a_warning(
    tmp_path: Path,
) -> None:
    """The user's choice wins, and the warning says how much of it did not decode."""
    target = tmp_path / "wrong.csv"
    target.write_bytes(TEXT.encode("cp1256"))

    result = preview(ImportRequest(target, "t", encoding="ascii"))

    assert result.rows, "the file must still load: refusing would block a file the user knows"
    warnings = [note for note in result.notes if note.startswith("تحذير")]
    assert warnings, result.notes
    assert "ascii" in warnings[0]
    assert "%" in warnings[0]
    assert "cp1256" in warnings[0], "the warning must name the encoding that would read it"


def test_an_automatic_guess_carries_no_warning(tmp_path: Path) -> None:
    """A file the detector read cleanly gets no warning at all."""
    target = tmp_path / "clean.csv"
    target.write_bytes(TEXT.encode("cp1256"))

    result = preview(ImportRequest(target, "t"))

    assert not any(note.startswith("تحذير") for note in result.notes), result.notes
