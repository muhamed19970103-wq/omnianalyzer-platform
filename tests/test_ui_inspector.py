"""The inspector: from a value a chart shows back to the exact source rows."""

from __future__ import annotations

import os

import duckdb
import numpy as np
import pandas as pd
import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from omni.ui.app import create_app
from omni.ui.inspector import SourceInspector


def frame() -> pd.DataFrame:
    """Arabic column names, forty rows, four categories."""
    rng = np.random.default_rng(7)
    return pd.DataFrame(
        {
            "المنطقة": [f"منطقة {index % 4 + 1}" for index in range(40)],
            "المبلغ": rng.integers(5_000, 90_000, 40).astype(float),
        }
    )


def inspector() -> SourceInspector:
    """An inspector over an in-memory copy of the frame."""
    data = frame()
    connection = duckdb.connect()
    connection.register("designer", data)
    return SourceInspector(connection, "designer", value_field="المبلغ", category_field="المنطقة")


@pytest.fixture(scope="module")
def app():
    """One application for the module."""
    return create_app()


@pytest.mark.usefixtures("app")
def test_the_inspector_lists_the_categories_a_chart_would_show() -> None:
    assert inspector().categories() == ["منطقة 1", "منطقة 2", "منطقة 3", "منطقة 4"]


@pytest.mark.usefixtures("app")
def test_the_row_count_matches_the_source() -> None:
    panel = inspector()
    panel.value.setCurrentText("منطقة 3")
    total = panel.show_rows()
    expected = int((frame()["المنطقة"] == "منطقة 3").sum())
    assert total == expected == 10
    assert panel.table.rowCount() == expected
    assert panel.table.columnCount() == 2


@pytest.mark.usefixtures("app")
def test_the_summary_names_the_column_and_the_count() -> None:
    panel = inspector()
    panel.value.setCurrentText("منطقة 2")
    panel.show_rows()
    assert "المنطقة = منطقة 2" in panel.summary.text()
    assert "10" in panel.summary.text()


@pytest.mark.usefixtures("app")
def test_an_unknown_value_returns_no_rows() -> None:
    panel = inspector()
    assert panel.rows_for("لا يوجد") == []
    panel.value.setCurrentText("منطقة 1")
    panel.show_rows()
    assert panel.table.rowCount() == 10


@pytest.mark.usefixtures("app")
def test_every_shown_row_belongs_to_the_chosen_category() -> None:
    """A row of another category on screen would be a wrong answer, not a style."""
    panel = inspector()
    panel.value.setCurrentText("منطقة 1")
    total = panel.show_rows()
    column = [panel.table.item(row, 0).text() for row in range(panel.table.rowCount())]
    assert set(column) == {"منطقة 1"}, column
    assert panel.table.rowCount() == total == 10
    assert len(panel.rows_for("منطقة 1")) == 10


@pytest.mark.usefixtures("app")
def test_switching_category_replaces_every_row() -> None:
    panel = inspector()
    panel.value.setCurrentText("منطقة 1")
    panel.show_rows()
    panel.value.setCurrentText("منطقة 3")
    panel.show_rows()
    column = [panel.table.item(row, 0).text() for row in range(panel.table.rowCount())]
    assert set(column) == {"منطقة 3"}, column
