"""Sample projects: deterministic, small, and loadable as real files."""

from __future__ import annotations

import ast
from pathlib import Path

import duckdb
import pandas as pd
import pytest

from omni.imports import ImportRequest, preview
from omni.samples import get_project, list_projects, materialise, payloads
from omni.templates import validate_design

SAMPLES_DIR = Path(__file__).resolve().parents[1] / "src" / "omni" / "samples"


def test_there_are_three_projects() -> None:
    assert len(list_projects()) >= 3
    assert {project.project_id for project in list_projects()} >= {
        "ledger-sample",
        "sales-sample",
        "stock-sample",
    }


def test_ids_are_unique_and_personas_present() -> None:
    ids = [project.project_id for project in list_projects()]
    assert len(set(ids)) == len(ids)
    for project in list_projects():
        assert project.persona.strip()
        assert project.name.strip()
        assert project.description.strip()


def test_every_project_has_tables_and_a_valid_design() -> None:
    for project in list_projects():
        assert project.tables
        assert all(not frame.empty for frame in project.tables.values())
        assert validate_design(project.design) == [], project.project_id


def test_the_data_is_deterministic_across_calls() -> None:
    first = get_project("ledger-sample").tables["الدفتر"]
    second = get_project("ledger-sample").tables["الدفتر"]
    pd.testing.assert_frame_equal(first, second)


def test_an_unknown_project_is_refused() -> None:
    with pytest.raises(KeyError, match="no sample project"):
        get_project("لا-يوجد")


def test_payloads_are_plain_data_with_row_counts() -> None:
    payload = payloads()[0]
    assert isinstance(payload["tables"]["الدفتر"], int)
    assert payload["tables"]["الدفتر"] > 0
    assert set(payload) == {"id", "name", "description", "persona", "tables", "design"}


def test_materialise_writes_csv_files_that_import_cleanly(tmp_path: Path) -> None:
    written = materialise("ledger-sample", tmp_path)
    assert written
    for path in written.values():
        assert path.is_file()
        result = preview(ImportRequest(path, "الدفتر"))
        assert result.row_count == 36
        assert result.columns == ("الشهر", "الحساب", "المنطقة", "المبلغ", "المستند")


def test_a_materialised_sample_loads_into_duckdb(tmp_path: Path) -> None:
    written = materialise("sales-sample", tmp_path)
    connection = duckdb.connect()
    connection.register("المبيعات", pd.read_csv(written["المبيعات"]))
    total = connection.execute("SELECT sum(الإيراد) FROM المبيعات").fetchone()[0]
    assert total > 0


def test_stock_closing_balance_is_consistent() -> None:
    frame = get_project("stock-sample").tables["المخزون"]
    expected = frame["الرصيد الافتتاحي"] + frame["الوارد"] - frame["المنصرف"]
    assert (frame["الرصيد الختامي"] == expected).all()


def test_the_package_imports_no_qt_and_no_ui() -> None:
    for path in SAMPLES_DIR.glob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                assert not any(alias.name.startswith("PySide6") for alias in node.names)
            if isinstance(node, ast.ImportFrom) and node.module:
                assert not node.module.startswith("PySide6")
                assert not node.module.startswith("omni.ui")
