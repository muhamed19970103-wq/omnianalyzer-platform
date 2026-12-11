"""Importing a file: what it is, what it holds, and what it becomes."""

from __future__ import annotations

import ast
from pathlib import Path

import duckdb
import pandas as pd
import pytest

from omni.imports import SUPPORTED_KINDS, ImportRequest, detect_kind, execute, plan, preview

IMPORTS_DIR = Path(__file__).resolve().parents[1] / "src" / "omni" / "imports"
FRAME = pd.DataFrame({"البند": ["إيجار", "رواتب"], "المبلغ": [12000.0, 85000.0]})


@pytest.fixture
def csv_file(tmp_path: Path) -> Path:
    """A small comma-separated file with Arabic headers."""
    target = tmp_path / "ledger.csv"
    FRAME.to_csv(target, index=False, encoding="utf-8")
    return target


@pytest.fixture
def tsv_file(tmp_path: Path) -> Path:
    """The same data, tab separated."""
    target = tmp_path / "ledger.tsv"
    FRAME.to_csv(target, index=False, sep="\t", encoding="utf-8")
    return target


@pytest.fixture
def xlsx_file(tmp_path: Path) -> Path:
    """The same data in a workbook with two sheets."""
    target = tmp_path / "ledger.xlsx"
    with pd.ExcelWriter(target) as writer:
        FRAME.to_excel(writer, sheet_name="الدفتر", index=False)
        FRAME.head(1).to_excel(writer, sheet_name="ملخص", index=False)
    return target


@pytest.fixture
def parquet_file(tmp_path: Path) -> Path:
    """The same data as parquet."""
    target = tmp_path / "ledger.parquet"
    FRAME.to_parquet(target, index=False)
    return target


def test_every_supported_suffix_maps_to_a_kind() -> None:
    assert SUPPORTED_KINDS[".csv"] == "csv"
    assert SUPPORTED_KINDS[".xlsx"] == "xlsx"
    assert SUPPORTED_KINDS[".parquet"] == "parquet"
    assert detect_kind("a/b/ملف.CSV") == "csv"


def test_an_unknown_suffix_is_refused() -> None:
    with pytest.raises(ValueError, match="صيغة غير مدعومة"):
        detect_kind("photo.heic")


def test_preview_reads_columns_and_rows_of_a_csv(csv_file: Path) -> None:
    result = preview(ImportRequest(csv_file, "ledger"))
    assert result.kind == "csv"
    assert result.columns == ("البند", "المبلغ")
    assert result.rows[0] == ("إيجار", 12000.0)
    assert result.row_count == 2
    assert result.delimiter == ","


def test_preview_sniffs_a_tab_separator(tsv_file: Path) -> None:
    result = preview(ImportRequest(tsv_file, "ledger"))
    assert result.delimiter == "\t"
    assert result.columns == ("البند", "المبلغ")


def test_preview_reads_a_named_sheet(xlsx_file: Path) -> None:
    summary = preview(ImportRequest(xlsx_file, "ملخص", sheet="ملخص"))
    assert summary.sheet == "ملخص"
    assert summary.row_count == 1
    assert summary.columns == ("البند", "المبلغ")


def test_preview_reads_parquet(parquet_file: Path) -> None:
    result = preview(ImportRequest(parquet_file, "ledger"))
    assert result.kind == "parquet"
    assert result.row_count == 2


def test_preview_limits_the_rows_it_shows(csv_file: Path) -> None:
    result = preview(ImportRequest(csv_file, "ledger"), limit=1)
    assert len(result.rows) == 1
    assert result.row_count == 2


def test_preview_notes_an_empty_file(tmp_path: Path) -> None:
    empty = tmp_path / "empty.csv"
    empty.write_text("البند,المبلغ\n", encoding="utf-8")
    result = preview(ImportRequest(empty, "empty"))
    assert result.rows == ()
    assert any("بلا صفوف" in note for note in result.notes)


def test_preview_is_plain_data(csv_file: Path) -> None:
    payload = preview(ImportRequest(csv_file, "ledger")).as_dict()
    assert payload["columns"] == ["البند", "المبلغ"]
    assert payload["rows"][0] == ["إيجار", 12000.0]


def test_plan_lists_the_steps(csv_file: Path) -> None:
    steps = plan(ImportRequest(csv_file, "ledger"))
    assert any("قراءة الملف" in step for step in steps)
    assert any("إنشاء الجدول: ledger" in step for step in steps)


def test_execute_registers_the_table(csv_file: Path) -> None:
    connection = duckdb.connect()
    rows = execute(ImportRequest(csv_file, "ledger"), connection)
    assert rows == 2
    total = connection.execute("SELECT count(*) FROM ledger").fetchone()[0]
    assert total == 2


def test_execute_refuses_an_empty_table_name(csv_file: Path) -> None:
    with pytest.raises(ValueError, match="اسم الجدول"):
        execute(ImportRequest(csv_file, "  "), duckdb.connect())


def test_execute_refuses_a_file_without_rows(tmp_path: Path) -> None:
    empty = tmp_path / "empty.csv"
    empty.write_text("البند,المبلغ\n", encoding="utf-8")
    with pytest.raises(ValueError, match="بلا صفوف"):
        execute(ImportRequest(empty, "empty"), duckdb.connect())


def test_the_service_imports_no_qt_and_no_ui() -> None:
    for path in IMPORTS_DIR.glob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                assert not any(alias.name.startswith("PySide6") for alias in node.names)
            if isinstance(node, ast.ImportFrom) and node.module:
                assert not node.module.startswith("PySide6")
                assert not node.module.startswith("omni.ui")


def test_the_sheet_the_reader_picked_is_the_sheet_that_is_imported(tmp_path: Path) -> None:
    """ورقة «المشتريات» معروضة في المعاينة ومستوردة، مش ورقة «المبيعات» الأولى.

    الاستيراد كان بياخد `result.tables[0]` وكإن الورقة اللي اتختارت مش موجودة،
    فمحمد يشوف مشتريات في المعاينة وتدخل مبيعات من غير أي رسالة.
    """
    from openpyxl import Workbook

    from omni.imports.service import ImportRequest, execute, preview

    book = Workbook()
    sales = book.active
    sales.title = "Sales"
    sales.append(["account", "amount"])
    sales.append(["S-1", 100])
    purchases = book.create_sheet("Purchases")
    purchases.append(["supplier", "total"])
    purchases.append(["P-1", 900])
    path = tmp_path / "two-sheets.xlsx"
    book.save(path)

    shown = preview(ImportRequest(path, "wb", sheet="Purchases"))
    connection = duckdb.connect()
    execute(ImportRequest(path, "wb", sheet="Purchases"), connection)

    assert shown.sheet == "Purchases"
    assert [row[0] for row in connection.execute("DESCRIBE wb").fetchall()] == [
        "supplier",
        "total",
    ]
    assert connection.execute("SELECT * FROM wb").fetchall() == [("P-1", 900)]


def test_a_sheet_that_is_not_in_the_workbook_is_named_not_ignored(tmp_path: Path) -> None:
    """ورقة مش موجودة: رسالة بالاسم والورقات اللي فيه، مش استيراد الورقة الأولى."""
    from openpyxl import Workbook

    from omni.core.exceptions import OmniValueError
    from omni.imports.service import ImportRequest, execute

    book = Workbook()
    book.active.title = "Sales"
    book.active.append(["account", "amount"])
    book.active.append(["S-1", 100])
    path = tmp_path / "one-sheet.xlsx"
    book.save(path)

    connection = duckdb.connect()
    with pytest.raises(OmniValueError) as caught:
        execute(ImportRequest(path, "wb", sheet="Purchases"), connection)
    assert caught.value.code == "OMNI-IO-017"
    assert "Purchases" in str(caught.value)
