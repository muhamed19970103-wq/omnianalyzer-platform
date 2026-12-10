"""قارئ الملفات بيقرا الشيت صف صف، والـCSV من الديسك مش من نسخة كاملة في الذاكرة.

الفرق مش تفصيلة: على مليون صف، ``to_python`` بيبني الشيت كله جوه calamine وبعدها
الكود بينسخه تاني، و``read_bytes`` بيحط الملف مرتين (بايتات + نص) فوق الصفوف.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import openpyxl
import pytest
import python_calamine

from omni.ingest.encoding import EncodingError
from omni.ingest.readers import read_text_sheet, read_workbook

FIXTURES = Path(__file__).parent / "fuzz" / "fixtures"


def test_a_text_file_is_not_slurped_before_it_is_parsed(tmp_path, monkeypatch) -> None:
    """الـCSV بيتقرا وهو بيتفك، مش بـ``read_bytes`` الأول."""
    path = tmp_path / "sales.csv"
    path.write_text("name,amount\nقاهرة,10\nجيزة,20\n", encoding="utf-8")

    def refuse(*_args: Any, **_kwargs: Any) -> bytes:
        raise AssertionError("read_bytes on a text file: الملف بيتحمّل كله قبل ما يتقرا")

    monkeypatch.setattr(Path, "read_bytes", refuse)
    sheet, encoding = read_text_sheet(path)
    assert sheet.rows == [["name", "amount"], ["قاهرة", "10"], ["جيزة", "20"]]
    assert encoding == "utf-8"


def test_a_text_file_is_not_loaded_into_a_stringio(tmp_path, monkeypatch) -> None:
    """مفيش نسخة نصية كاملة من الملف قبل القراءة."""
    path = tmp_path / "sales.csv"
    path.write_text("name,amount\nقاهرة,10\n", encoding="utf-8")

    def refuse(*_args: Any, **_kwargs: Any) -> Any:
        raise AssertionError("StringIO: الملف اتحوّل لنص كامل في الذاكرة")

    monkeypatch.setattr("omni.ingest.readers.io.StringIO", refuse)
    sheet, _encoding = read_text_sheet(path)
    assert sheet.rows == [["name", "amount"], ["قاهرة", "10"]]


def test_a_workbook_is_pulled_row_by_row(monkeypatch) -> None:
    """الشيت بيتسحب بـ``iter_rows``، مش ``to_python`` اللي بيبني نسخة كاملة الأول."""
    original = python_calamine.CalamineSheet.to_python

    def refuse(_self: object, *_args: Any, **_kwargs: Any) -> Any:
        raise AssertionError("to_python: الشيت كله اتبنى في الذاكرة قبل القراءة")

    monkeypatch.setattr(python_calamine.CalamineSheet, "to_python", refuse, raising=False)
    try:
        sheets = read_workbook(FIXTURES / "seed.xls")
    finally:
        monkeypatch.setattr(python_calamine.CalamineSheet, "to_python", original, raising=False)
    assert sheets
    assert sheets[0].rows


def test_the_row_stream_matches_what_calamine_builds_whole(tmp_path) -> None:
    """``iter_rows`` و``to_python`` بيدوا نفس الصفوف: خانات فاضية وخلايا مدموجة."""
    path = tmp_path / "sparse.xlsx"
    book = openpyxl.Workbook()
    sheet = book.active
    sheet["A1"], sheet["B1"] = "name", "amount"
    sheet["A2"], sheet["B2"] = "قاهرة", 10
    sheet["A3"], sheet["B3"] = "جيزة", 20
    sheet.merge_cells("A4:B4")
    sheet["A4"] = "total"
    sheet["F10"] = "بعيد"
    book.save(path)

    workbook = python_calamine.CalamineWorkbook.from_path(str(path))
    whole = [list(row) for row in workbook.get_sheet_by_name(workbook.sheet_names[0]).to_python()]
    read = read_workbook(path)
    assert read[0].rows == whole
    assert read[0].merged_ranges == tuple(
        workbook.get_sheet_by_name(workbook.sheet_names[0]).merged_cell_ranges
    )


def test_a_declared_encoding_that_cannot_decode_still_says_so(tmp_path) -> None:
    """ترميز غلط بيتقال صريح، مش صفوف ناقصة."""
    path = tmp_path / "broken.csv"
    path.write_bytes("name\nقاهرة\n".encode("cp1256"))
    with pytest.raises(EncodingError) as caught:
        read_text_sheet(path, encoding="utf-8")
    assert caught.value.code == "OMNI-ING-012"
