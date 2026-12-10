"""A saved view on the dashboard: the filters and the chart come back, or it is not saved."""

from __future__ import annotations

import os

import duckdb
import pandas as pd
import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from omni.ui.app import create_app
from omni.ui.grid import DuckTableModel
from omni.ui.shell.dashboard import DashboardScreen


def model() -> DuckTableModel:
    """Three cities and two kinds, so a filter and a grouping both have work to do."""
    frame = pd.DataFrame(
        {
            "city": ["القاهرة", "القاهرة", "الجيزة", "الإسكندرية"],
            "kind": ["مبيعات", "مشتريات", "مبيعات", "مبيعات"],
            "amount": [100.0, 50.0, 300.0, 25.0],
        }
    )
    connection = duckdb.connect()
    connection.register("src", frame)
    return DuckTableModel(connection, "src")


@pytest.fixture(scope="module", autouse=True)
def app():
    """One application for the whole module."""
    return create_app([])


@pytest.fixture
def screen():
    """A dashboard over the fixture table, shown so its controls can be pressed."""
    board = DashboardScreen(model())
    board.resize(900, 520)
    board.show()
    QApplication.instance().processEvents()
    yield board
    board.close()


def test_a_saved_view_brings_its_filters_and_its_chart_back(screen) -> None:
    screen.filter_by("city", "القاهرة")
    screen.dimension_box.setCurrentText("kind")
    screen.save_bookmark("عرض المدير")
    screen.clear_filter()
    screen.dimension_box.setCurrentText("city")
    assert screen.active_filters() == {}

    screen.apply_bookmark("عرض المدير")

    assert screen.active_filters() == {"city": "القاهرة"}
    assert screen.chart_state()["dimension"] == "kind"


def test_the_save_button_stores_the_view_the_reader_named(screen) -> None:
    screen.filter_by("kind", "مبيعات")
    screen.bookmark_name.setText("مبيعات فقط")
    screen.bookmark_save.click()
    QApplication.instance().processEvents()

    assert screen.bookmarks() == ["مبيعات فقط"]
    assert screen.bookmark_box.findText("مبيعات فقط") >= 0
    assert screen.bookmark_status.text() != ""


def test_choosing_a_saved_view_restores_it(screen) -> None:
    screen.filter_by("city", "الجيزة")
    screen.save_bookmark("الجيزة")
    screen.clear_filter()
    index = screen.bookmark_box.findText("الجيزة")
    assert index >= 0

    screen.bookmark_box.setCurrentIndex(index)
    QApplication.instance().processEvents()

    assert screen.active_filters() == {"city": "الجيزة"}


def test_deleting_a_view_takes_it_out_of_the_list(screen) -> None:
    screen.save_bookmark("مؤقت")
    assert "مؤقت" in screen.bookmarks()

    assert screen.delete_bookmark("مؤقت") is True

    assert "مؤقت" not in screen.bookmarks()
    assert screen.bookmark_box.findText("مؤقت") < 0


def test_a_view_saved_under_no_name_is_refused(screen) -> None:
    with pytest.raises(ValueError, match="a saved view needs a name"):
        screen.save_bookmark("   ")
