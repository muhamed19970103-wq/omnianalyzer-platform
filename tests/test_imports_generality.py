"""The import layer reads what a general user actually has on disk.

Arabic Windows exports arrive as cp1256 far more often than as UTF-8, and an
Excel workbook usually holds more than one sheet. Reading either of those wrong
is silent: the file opens and the data is garbage, or one sheet of ten is
imported and nobody notices.
"""

from __future__ import annotations

from pathlib import Path

import duckdb
import openpyxl
import pytest

from omni.imports.service import (
    ImportRequest,
    detect_kind,
    execute,
    plan,
    preview,
    resolved_encoding,
)

ARABIC = "الاسم,المبلغ\nأحمد,1200\nفاطمة,900\n"  # noqa: RUF001


def _cp1256(path: Path) -> Path:
    """An Arabic CSV the way a Windows Arabic Excel writes it."""
    path.write_bytes(ARABIC.replace("\n", "\r\n").encode("cp1256"))
    return path


def test_cp1256_csv_is_read_as_arabic(tmp_path: Path) -> None:
    """A cp1256 file reads as Arabic instead of replacement marks."""
    path = _cp1256(tmp_path / "q.csv")
    request = ImportRequest(path, "q")
    assert resolved_encoding(request).encoding == "cp1256"
    answer = preview(request)
    assert answer.columns == ("الاسم", "المبلغ")
    assert answer.rows[0] == ("أحمد", 1200)
    assert answer.rows[1] == ("فاطمة", 900)
    assert answer.row_count == 2
    assert any("cp1256" in note and "تلقائي" in note for note in answer.notes), answer.notes


def test_utf8_with_bom_loses_the_mark(tmp_path: Path) -> None:
    """A BOM is honoured, so the first column name has no invisible mark."""
    path = tmp_path / "b.csv"
    path.write_bytes(ARABIC.encode("utf-8-sig"))
    answer = preview(ImportRequest(path, "b"))
    assert answer.columns[0] == "الاسم"
    assert answer.columns[0].startswith("\ufeff") is False
    assert any("utf-8-sig" in note for note in answer.notes), answer.notes


def test_the_users_own_encoding_wins(tmp_path: Path) -> None:
    """An explicit choice is used as given, and the note says it was the user's."""
    path = _cp1256(tmp_path / "q.csv")
    answer = preview(ImportRequest(path, "q", encoding="utf-8"))
    assert any("اختيارك" in note for note in answer.notes), answer.notes
    assert "\ufffd" in str(answer.columns[0]) or answer.columns[0] != "الاسم"


def test_plan_names_the_detected_encoding(tmp_path: Path) -> None:
    """The steps the user reads name the encoding that will actually be used."""
    steps = plan(ImportRequest(_cp1256(tmp_path / "q.csv"), "q"))
    assert any("cp1256" in step for step in steps), steps


def _three_sheets(path: Path) -> Path:
    workbook = openpyxl.Workbook()
    workbook.active.title = "يناير"
    workbook.active.append(["الشهر", "المبيعات"])
    workbook.active.append(["يناير", 10])
    for name, value in (("فبراير", 20), ("مارس", 30)):
        sheet = workbook.create_sheet(name)
        sheet.append(["الشهر", "المبيعات"])
        sheet.append([name, value])
    workbook.save(path)
    return path


def test_every_sheet_is_listed(tmp_path: Path) -> None:
    """The preview names all three sheets, not only the one it read."""
    path = _three_sheets(tmp_path / "s.xlsx")
    answer = preview(ImportRequest(path, "s"))
    assert answer.sheets == ("يناير", "فبراير", "مارس")
    assert answer.sheet == "يناير"


def test_a_chosen_sheet_is_the_one_read(tmp_path: Path) -> None:
    """Asking for the third sheet previews the third sheet's rows."""
    path = _three_sheets(tmp_path / "s.xlsx")
    answer = preview(ImportRequest(path, "s", sheet="مارس"))
    assert answer.sheet == "مارس"
    assert answer.rows[0] == ("مارس", 30)


def test_unsupported_suffix_speaks_arabic(tmp_path: Path) -> None:
    """An unreadable suffix is refused with a sentence, not a traceback type."""
    path = tmp_path / "x.xyz"
    path.write_bytes(b"\x00\x01\x02\x03binary junk with no shape\x00")
    with pytest.raises(ValueError, match="صيغة غير مدعومة"):
        preview(ImportRequest(path, "x"))


def test_execute_streams_cp1256_into_a_table(tmp_path: Path) -> None:
    """The load path uses the same decision, so the table holds real Arabic."""
    connection = duckdb.connect()
    try:
        rows = execute(ImportRequest(_cp1256(tmp_path / "q.csv"), "q"), connection, stream=True)
        assert rows == 2
        first = connection.execute('SELECT "الاسم" FROM q ORDER BY "المبلغ" DESC').fetchone()
        assert first is not None
        assert first[0] == "أحمد"
    finally:
        connection.close()


def test_xml_rows_come_from_the_repeated_element(tmp_path: Path) -> None:
    """An XML document becomes a table from its repeated rows, not from its tags."""
    path = tmp_path / "q.xml"
    path.write_text(
        '<?xml version="1.0" encoding="utf-8"?>'
        "<sales><row><name>أحمد</name><amount>1200</amount></row>"
        "<row><name>فاطمة</name><amount>900</amount></row></sales>",
        encoding="utf-8",
    )
    answer = preview(ImportRequest(path, "q"))
    assert answer.kind == "xml"
    assert answer.columns == ("name", "amount")
    assert answer.rows == (("أحمد", "1200"), ("فاطمة", "900"))
    assert any("row" in note for note in answer.notes), answer.notes


def test_xml_without_repeated_rows_says_so(tmp_path: Path) -> None:
    """A document with one element of each name gets a sentence, not a crash."""
    path = tmp_path / "one.xml"
    path.write_text("<root><a>1</a><b>2</b></root>", encoding="utf-8")
    answer = preview(ImportRequest(path, "one"))
    assert answer.rows == ()
    assert any("لا يوجد عنصر متكرر" in note for note in answer.notes), answer.notes


def test_a_file_with_no_extension_is_recognised_by_its_bytes(tmp_path: Path) -> None:
    """The bytes decide when the name says nothing: JSON, XML and CSV all land right."""
    payloads = {
        "data": ('{"rows": [{"a": 1}]}', "json"),
        "feed": ('<?xml version="1.0"?><r><row><a>1</a></row><row><a>2</a></row></r>', "xml"),
        "export": ("a,b\n1,2\n3,4\n", "csv"),
    }
    for name, (body, expected) in payloads.items():
        path = tmp_path / name
        path.write_text(body, encoding="utf-8")
        assert detect_kind(path) == expected, name


def test_a_txt_holding_json_is_read_as_json(tmp_path: Path) -> None:
    """A generic suffix does not override what the file actually holds."""
    path = tmp_path / "payload.txt"
    path.write_text('{"a": 1}', encoding="utf-8")
    assert detect_kind(path) == "json"


def test_a_specific_suffix_still_wins(tmp_path: Path) -> None:
    """A real .csv stays a CSV even when its first line looks like nothing special."""
    path = tmp_path / "t.csv"
    path.write_text("a,b\n1,2\n", encoding="utf-8")
    assert detect_kind(path) == "csv"


def test_a_broken_workbook_is_a_sentence_not_a_traceback(tmp_path: Path) -> None:
    """A file named .xlsx that holds junk says what to check, in Arabic."""
    path = tmp_path / "bad.xlsx"
    path.write_bytes(b"this is not a workbook at all")
    with pytest.raises(ValueError, match="المصنف"):
        preview(ImportRequest(path, "bad"))


def test_a_broken_database_is_a_sentence_not_a_traceback(tmp_path: Path) -> None:
    """A file named .sqlite that holds junk names the database, not the parser."""
    path = tmp_path / "bad.sqlite"
    path.write_bytes(b"not a database")
    with pytest.raises(ValueError, match="قاعدة البيانات"):
        preview(ImportRequest(path, "bad"))


def test_a_good_file_is_untouched_by_the_guard(tmp_path: Path) -> None:
    """The guard only speaks when something failed."""
    path = tmp_path / "ok.csv"
    path.write_text("a,b\n1,2\n", encoding="utf-8")
    assert preview(ImportRequest(path, "ok")).rows == ((1, 2),)


def test_the_load_path_explains_a_broken_file_too(tmp_path: Path) -> None:
    """Loading a broken workbook fails with the same sentence as previewing it."""
    connection = duckdb.connect()
    try:
        path = tmp_path / "bad.xlsx"
        path.write_bytes(b"still not a workbook")
        with pytest.raises(ValueError, match="المصنف"):
            execute(ImportRequest(path, "bad"), connection)
    finally:
        connection.close()
