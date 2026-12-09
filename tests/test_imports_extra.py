"""Every file kind the import screen offers, opened from a real file."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import duckdb
import pytest

pytest.importorskip("pymupdf")
pytest.importorskip("docx")
pytest.importorskip("openpyxl")

import openpyxl
import pymupdf
from docx import Document

from omni.imports import ImportRequest, detect_kind, execute, plan, preview


@pytest.fixture
def pdf_file(tmp_path: Path) -> Path:
    """A three page PDF with a real text layer."""
    target = tmp_path / "book.pdf"
    document = pymupdf.open()
    for number in range(3):
        page = document.new_page()
        page.insert_text((72, 100), f"Entry {number} - debit 1500.50 - ref REF{number:03d}")
    document.save(target)
    document.close()
    return target


@pytest.fixture
def docx_file(tmp_path: Path) -> Path:
    """A Word file with three paragraphs."""
    target = tmp_path / "note.docx"
    document = Document()
    for number in range(3):
        document.add_paragraph(f"بند رقم {number}: مبلغ {number * 10}.00")
    document.save(target)
    return target


@pytest.fixture
def json_file(tmp_path: Path) -> Path:
    """A JSON file whose top level is an array of records."""
    target = tmp_path / "rows.json"
    records = [
        {"id": number, "name": f"بند {number}", "amount": number * 1.5} for number in range(4)
    ]
    target.write_text(json.dumps(records, ensure_ascii=False), encoding="utf-8")
    return target


@pytest.fixture
def sqlite_file(tmp_path: Path) -> Path:
    """A SQLite database with one table of 100 rows."""
    target = tmp_path / "office.db"
    connection = sqlite3.connect(target)
    connection.execute("CREATE TABLE entries (id INTEGER, name TEXT, amount REAL)")
    connection.executemany(
        "INSERT INTO entries VALUES (?, ?, ?)",
        [(number, f"بند {number}", number * 2.0) for number in range(100)],
    )
    connection.commit()
    connection.close()
    return target


@pytest.fixture
def eml_file(tmp_path: Path) -> Path:
    """A one message mail file."""
    target = tmp_path / "mail.eml"
    target.write_text(
        "From: sender@example.com\nTo: user@example.com\nSubject: تقرير\n"
        "Date: Tue, 8 Dec 2026 10:00:00 +0200\n\nمرحبًا، هذا نص الرسالة.\n",  # noqa: RUF001
        encoding="utf-8",
    )
    return target


def test_a_pdf_opens_page_by_page(pdf_file: Path) -> None:
    result = preview(ImportRequest(pdf_file, "book"))
    assert result.kind == "pdf"
    assert result.columns == ("الصفحة", "النص", "طبقة نص")
    assert result.row_count == 3
    assert result.rows[0][0] == 1
    assert any("موجودة" in note for note in result.notes)


def test_a_pdf_loads_as_a_table_of_pages(pdf_file: Path) -> None:
    connection = duckdb.connect()
    rows = execute(ImportRequest(pdf_file, "book"), connection)
    assert rows == 3
    assert connection.execute("SELECT count(*) FROM book").fetchone()[0] == 3


def test_a_word_file_opens_as_paragraphs(docx_file: Path) -> None:
    result = preview(ImportRequest(docx_file, "note"))
    assert result.kind == "docx"
    assert result.row_count == 3
    assert "بند رقم 0" in result.rows[0][1]


def test_a_word_file_loads_as_a_table(docx_file: Path) -> None:
    connection = duckdb.connect()
    assert execute(ImportRequest(docx_file, "note"), connection) == 3
    assert connection.execute("SELECT count(*) FROM note").fetchone()[0] == 3


def test_a_json_file_opens_as_records(json_file: Path) -> None:
    result = preview(ImportRequest(json_file, "rows"))
    assert result.kind == "json"
    assert result.columns == ("id", "name", "amount")
    assert result.row_count == 4
    assert result.rows[0][0] == 0


def test_a_json_file_loads_as_a_table(json_file: Path) -> None:
    connection = duckdb.connect()
    assert execute(ImportRequest(json_file, "rows"), connection) == 4
    assert connection.execute("SELECT sum(amount) FROM rows").fetchone()[0] == pytest.approx(9.0)


def test_a_sqlite_file_opens_read_only(sqlite_file: Path) -> None:
    result = preview(ImportRequest(sqlite_file, "entries"))
    assert result.kind == "sqlite"
    assert result.columns == ("id", "name", "amount")
    assert result.row_count == 100
    assert result.sheet == "entries"


def test_a_sqlite_file_loads_every_row(sqlite_file: Path) -> None:
    connection = duckdb.connect()
    assert execute(ImportRequest(sqlite_file, "entries"), connection) == 100
    assert connection.execute("SELECT count(*) FROM entries").fetchone()[0] == 100


def test_a_mail_file_opens_as_one_row(eml_file: Path) -> None:
    result = preview(ImportRequest(eml_file, "mail"))
    assert result.kind == "eml"
    assert result.row_count == 1
    assert "تقرير" in result.rows[0][1]


def test_the_calamine_formats_are_accepted_by_name(tmp_path: Path) -> None:
    for suffix, kind in ((".xls", "xls"), (".xlsb", "xlsb"), (".ods", "ods")):
        assert detect_kind(f"a/b/sheet{suffix}") == kind
        steps = plan(ImportRequest(tmp_path / f"sheet{suffix}", "t"))
        assert any("إنشاء الجدول: t" in step for step in steps)


def test_the_plan_says_the_text_is_streamed(tmp_path: Path) -> None:
    target = tmp_path / "x.csv"
    target.write_text("a,b\n1,2\n", encoding="utf-8")
    steps = plan(ImportRequest(target, "x"))
    assert any("تدفق" in step for step in steps)


def test_an_excel_row_count_does_not_need_the_whole_file(tmp_path: Path) -> None:
    target = tmp_path / "big.xlsx"
    workbook = openpyxl.Workbook(write_only=True)
    sheet = workbook.create_sheet("قيود")
    sheet.append(["رقم", "مبلغ"])
    for number in range(5000):
        sheet.append([number, number * 2.0])
    workbook.save(target)
    result = preview(ImportRequest(target, "big"))
    assert result.row_count == 5000
    assert len(result.rows) == 20


def test_the_phase_three_streaming_engine_still_loads_a_text_file(tmp_path: Path) -> None:
    target = tmp_path / "stream.csv"
    target.write_text("a,b\n1,2\n3,4\n", encoding="utf-8")
    connection = duckdb.connect()
    rows = execute(ImportRequest(target, "s"), connection, stream=True)
    assert rows == 2
    assert connection.execute("SELECT count(*) FROM s").fetchone()[0] == 2
