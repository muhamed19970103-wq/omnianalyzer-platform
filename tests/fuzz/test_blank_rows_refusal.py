"""A file of blank lines is refused; a file with one real row is not.

Measured before this guard: three blank lines came back as ``row_count == 2`` and
imported with no word, so the screen showed an empty ledger and gave no reason for
it. The refusal is raised in the parent, on the preview the child returned, so the
isolation child never has to survive a refusal.
"""

from __future__ import annotations

from pathlib import Path

import duckdb
import pytest

from omni.core.exceptions import OmniError
from omni.imports import ImportRequest, execute, preview

BLANK_CODE = "OMNI-IO-011"


def _code(call: object) -> str:
    with pytest.raises(OmniError) as caught:
        call()  # type: ignore[operator]
    return caught.value.code


def test_a_file_of_blank_lines_is_refused(tmp_path: Path) -> None:
    blank = tmp_path / "blank.csv"
    blank.write_text("\n\n\n", encoding="utf-8")
    assert _code(lambda: preview(ImportRequest(blank, "t"))) == BLANK_CODE
    assert _code(lambda: execute(ImportRequest(blank, "t"), duckdb.connect())) == BLANK_CODE


def test_a_header_followed_only_by_blank_lines_is_refused(tmp_path: Path) -> None:
    """The header names the columns; it is not data, so this file has no data rows."""
    padded = tmp_path / "padded.csv"
    padded.write_text("البند,المبلغ\n\n\n", encoding="utf-8")
    assert _code(lambda: preview(ImportRequest(padded, "t"))) == BLANK_CODE
    assert _code(lambda: execute(ImportRequest(padded, "t"), duckdb.connect())) == BLANK_CODE


def test_a_header_with_one_real_row_still_imports(tmp_path: Path) -> None:
    """The boundary the other way: one data row is a file with data."""
    good = tmp_path / "good.csv"
    good.write_text("البند,المبلغ\nإيجار,12000\n\n", encoding="utf-8")  # noqa: RUF001  # Arabic input under test; the ambiguous letter is the data
    connection = duckdb.connect()
    assert execute(ImportRequest(good, "t"), connection) == 1
    assert connection.execute("SELECT count(*) FROM t").fetchone()[0] == 1


def test_the_message_names_the_reason(tmp_path: Path) -> None:
    blank = tmp_path / "blank2.csv"
    blank.write_text("\n\n", encoding="utf-8")
    with pytest.raises(OmniError) as caught:
        preview(ImportRequest(blank, "t"))
    assert "كل السطور فاضية" in str(caught.value)
