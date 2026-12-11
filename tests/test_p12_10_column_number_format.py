"""P12-10 / P12-02: رقم واحد بصيغة واحدة في نفس العمود، على كل سطح.

العيب اللي الاختبار ده بيحرسه (مقيس 2026-12-11): تقرير ض.ق.م بيطبع
``1,250,000`` جنب ``1,249,875.50`` في نفس العمود، والشاشة بتقول
``1,250,000.00``. وملف الإكسل بيدي كل خانة عشرية ``#,##0.00`` فـ``0.0035``
بتظهر ``0.00``، والعدد الصحيح بياخد ``General`` بلا فواصل، والورقة مش RTL،
ورؤوس الأعمدة مش بتتكرر في الطباعة.
"""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path
from typing import Any

import duckdb
import openpyxl
import pytest

from omni.format.numbers import number_text
from omni.reporting.engine import number, table
from omni.reporting.model import ProvenanceRef
from omni.reporting.word import _prepare
from omni.storage.xlsx_stream import export_query

REF = ProvenanceRef(
    source_id="vat.json", path="vat.json", sha256="0" * 64, quote="vat", anchor="vat"
)


def _cell(label: str, value: str) -> Any:
    return number(label, label, lambda: Decimal(value), unit="", ref=REF, note_ar="")


def _vat_table(first: str, second: str) -> Any:
    """فترتين في نفس العمود: ده اللي بيطلّع رقمين بصيغتين."""
    rows = [
        ("2026-01", _cell("الدفاتر", first), _cell("الفواتير", "3")),
        ("2026-02", _cell("الدفاتر", second), _cell("الفواتير", "2")),
    ]
    return table(
        "ض.ق.م",
        "vat",
        ["الفترة", "الدفاتر", "الفواتير"],
        ["period", "ledger", "invoices"],
        rows,
    )


def test_the_paper_prints_one_format_per_column() -> None:
    """1,250,000 و1,249,875.50 في نفس العمود بيطلعوا بنفس الخانتين."""
    prepared = _prepare(_vat_table("1250000", "1249875.50"), "ar")
    assert [row[1] for row in prepared.rows] == ["1,250,000.00", "1,249,875.50"]


def test_the_paper_matches_what_the_screen_says() -> None:
    """نفس الرقم على الشاشة وعلى الورق: نفس الخانتين ونفس الفاصل."""
    prepared = _prepare(_vat_table("1250000", "1249875.50"), "ar")
    screen = [number_text(Decimal(value), "money") for value in ("1250000", "1249875.50")]
    assert [row[1] for row in prepared.rows] == screen


def test_a_count_column_stays_whole() -> None:
    """عمود أعداد صحيحة ما ياخدش خانتين عشريتين: 3 و2 مش 3.00 و2.00."""
    prepared = _prepare(_vat_table("1250000", "1249875.50"), "ar")
    assert [row[2] for row in prepared.rows] == ["3", "2"]


def test_a_tiny_value_is_not_printed_as_zero() -> None:
    """0.0035 مش صفر: الورق بيكتب الخانات اللي القيمة محتاجاها."""
    prepared = _prepare(_vat_table("0.0035", "0.0070"), "ar")
    assert [row[1] for row in prepared.rows] == ["0.0035", "0.0070"]


@pytest.fixture(scope="module")
def workbook_rows() -> list[tuple[float, int]]:
    """صفين: قيمة صغيرة وعدد صحيح كبير."""
    connection = duckdb.connect()
    connection.execute(
        "CREATE TABLE t AS SELECT * FROM "
        "(VALUES (0.0035::DOUBLE, 1234567::BIGINT)) AS v(small, big)"
    )
    return connection.execute("SELECT * FROM t").fetchall()  # type: ignore[return-value]


@pytest.mark.parametrize("writer", ["xlsxwriter", "direct"])
def test_the_workbook_carries_the_column_format_and_prints_in_arabic(
    writer: str, tmp_path: Path
) -> None:
    """صيغة الرقم من القيمة، والملف RTL، والرؤوس بتتكرر في الطباعة."""
    connection = duckdb.connect()
    connection.execute(
        "CREATE TABLE t AS SELECT * FROM (VALUES (0.0035::DOUBLE, 1234567::BIGINT), "
        "(1249875.50::DOUBLE, 1250000::BIGINT)) AS v(small, big)"
    )
    target = tmp_path / f"{writer}.xlsx"
    export_query(connection, "SELECT * FROM t", target, title="تقرير", writer=writer)

    sheet = openpyxl.load_workbook(target)["data"]
    assert sheet.sheet_view.rightToLeft is True
    assert sheet.print_title_rows == "$2:$2"
    small, big = next(sheet.iter_rows(min_row=3, max_row=3))
    assert small.number_format == "#,##0.0000"
    assert big.number_format == "#,##0"
