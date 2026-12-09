"""The bounds that make a hostile container cheap to refuse.

Two properties the isolation cannot show on its own: a preview stops reading one
row past what it shows, and a member that expands past its ceiling is refused
before it is decompressed. Both are measured here in the calling process, so the
count is the reader's own and not a copy of it inside a child.
"""

from __future__ import annotations

import sys
import zipfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import hostile_files as hostile
from omni.core.exceptions import OmniError
from omni.imports.service import _openpyxl_head
from omni.readers.bounds import expansion_problem

#: One row past the preview is what a bounded reader touches: the header, the
#: rows on screen, and one to know the sheet continues.
SLACK_ROWS = 4


def test_the_preview_stops_one_row_past_what_it_shows(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from openpyxl.worksheet._read_only import ReadOnlyWorksheet  # noqa: PLC0415 - patched here

    consumed: list[int] = []
    real_iter_rows = ReadOnlyWorksheet.iter_rows

    def _counted(self: ReadOnlyWorksheet, *args: object, **kwargs: object) -> object:
        for row in real_iter_rows(self, *args, **kwargs):  # type: ignore[arg-type]
            consumed.append(1)
            yield row

    monkeypatch.setattr(ReadOnlyWorksheet, "iter_rows", _counted)
    workbook = hostile.xlsx_bomb(tmp_path / "bomb.xlsx", rows=50_000)
    columns, rows, count, _sheet, _sheets = _openpyxl_head(workbook, None, 20)

    assert consumed, "the reader read nothing at all"
    assert len(consumed) <= 20 + 1 + SLACK_ROWS, (
        f"a preview of 20 rows read {len(consumed)} rows of a 50,000 row sheet"
    )
    assert len(rows) == 20, f"the preview should still show 20 rows, showed {len(rows)}"
    assert len(columns) == 8, "the header row is still the column names"
    # The sheet declares 50,000 rows and the count is that dimension minus the
    # header row, taken from the declaration rather than from a walk over data.
    assert count == 49_999, f"the declared dimension says 50,000 rows, the reader said {count}"


def test_a_word_part_that_expands_is_refused_before_it_is_read(tmp_path: Path) -> None:
    import zipfile  # noqa: PLC0415 - only this test opens the container

    document = hostile.docx_bomb(tmp_path / "bomb.docx", megabytes=40)
    with zipfile.ZipFile(document) as archive:
        problem = expansion_problem(archive.getinfo("word/document.xml"))
    assert problem is not None, "a 40 MB part behind a 120 KB file must be refused"
    assert "ratio" in problem


def test_an_honest_large_part_is_not_refused() -> None:
    import zipfile  # noqa: PLC0415 - only this test builds the record

    info = zipfile.ZipInfo("word/document.xml")
    info.file_size = 20 * 1024 * 1024
    info.compress_size = 2 * 1024 * 1024
    assert expansion_problem(info) is None, "a document that compresses ten times is a document"


def test_a_part_past_the_absolute_ceiling_is_refused() -> None:
    import zipfile  # noqa: PLC0415 - only this test builds the record

    info = zipfile.ZipInfo("word/document.xml")
    info.file_size = 512 * 1024 * 1024
    info.compress_size = 64 * 1024 * 1024
    problem = expansion_problem(info)
    assert problem is not None, "a 512 MB part must be refused"
    assert "past the" in problem


@pytest.mark.skipif(not Path("/proc/self/fd").exists(), reason="needs a proc filesystem")
def test_a_workbook_that_cannot_be_opened_leaves_no_handle_behind(tmp_path: Path) -> None:
    """A file opened before a failing load must be closed, not left to the collector.

    On Windows a leaked handle keeps the workbook locked: the user cannot rename
    or delete the file they just tried to import. The count of open descriptors
    is the measurement, taken around a load that fails.
    """
    target = tmp_path / "broken.xlsx"
    target.write_bytes(b"PK\x03\x04 this is not a workbook")
    before = len(list(Path("/proc/self/fd").iterdir()))
    with pytest.raises((OmniError, zipfile.BadZipFile)):  # the leak is the subject, not the type
        _openpyxl_head(target, None, 20)
    after = len(list(Path("/proc/self/fd").iterdir()))
    assert after <= before, f"the failing load left {after - before} descriptor(s) open"
