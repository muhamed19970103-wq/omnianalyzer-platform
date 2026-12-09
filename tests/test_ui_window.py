"""The main screen: right-to-left, wired, and renderable without a display."""

from __future__ import annotations

import os
from pathlib import Path

import duckdb
import pandas as pd
import pytest

from omni.commercial.state import STATE_ENV
from omni.desktop import build_window

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt

from omni.ui.app import apply_theme, create_app, main_window
from omni.ui.grid import DuckTableModel
from omni.ui.theme import dark_theme, light_theme, stylesheet


def model() -> DuckTableModel:
    """A small dataset, enough to exercise every panel."""
    frame = pd.DataFrame(
        {
            "finding": ["نقص مستندات", "خطأ تسجيل", "تأخر سداد"],
            "amount": [1200.5, -350.0, 98000.0],
            "region": [1, 2, 3],
        }
    )
    connection = duckdb.connect()
    connection.register("src", frame)
    return DuckTableModel(connection, "src")


@pytest.fixture(scope="module")
def app():
    """One application for the whole module."""
    return create_app([])


@pytest.mark.usefixtures("app")
def test_the_window_reads_right_to_left() -> None:
    window = main_window(model(), dataset_label="مجموعة تجريبية")
    assert window.layoutDirection() == Qt.LayoutDirection.RightToLeft
    assert window.grid.layoutDirection() == Qt.LayoutDirection.RightToLeft
    window.close()


@pytest.mark.usefixtures("app")
def test_every_panel_is_present() -> None:
    window = main_window(model(), dataset_label="مجموعة تجريبية")
    assert window.catalog.topLevelItemCount() == 1
    assert window.catalog.topLevelItem(0).childCount() == 3
    assert window.review.count() == len(window.review_items) == 0
    assert window.cell_label.text() != ""
    window.close()


@pytest.mark.usefixtures("app")
def test_selecting_a_cell_names_its_source() -> None:
    window = main_window(model(), dataset_label="مجموعة تجريبية")
    window.grid.setCurrentIndex(window.grid.model().index(1, 2))
    assert "amount" in window.cell_label.text()
    assert "الصف 2" in window.provenance_label.text()
    assert "finding" in window.row_text.toPlainText()
    window.close()


@pytest.mark.usefixtures("app")
def test_the_row_number_column_sits_where_reading_starts() -> None:
    window = main_window(model(), dataset_label="مجموعة تجريبية")
    assert window.grid.verticalHeader().isVisible() is False
    window.grid.setCurrentIndex(window.grid.model().index(0, 0))
    assert "رقم الصف" in window.cell_label.text()
    window.close()


def test_the_docks_show_no_buttons() -> None:
    window = main_window(model(), dataset_label="مجموعة تجريبية")
    for dock in (window.source_dock, window.findChild(type(window.source_dock), "catalogDock")):
        assert dock is not None
        assert dock.features() == dock.DockWidgetFeature.NoDockWidgetFeatures
    assert window.grid.isCornerButtonEnabled() is False
    window.close()


def test_the_last_row_is_reachable() -> None:
    window = main_window(model(), dataset_label="مجموعة تجريبية")
    window.go_to_last_row()
    assert window.grid.currentIndex().row() == 2
    window.close()


def test_a_screen_renders_to_an_image(app, tmp_path: Path) -> None:
    apply_theme(app, "light")
    window = main_window(model(), dataset_label="مجموعة تجريبية")
    window.resize(900, 620)
    window.show()
    app.processEvents()
    target = tmp_path / "screen.png"
    assert window.grab().save(str(target))
    assert target.stat().st_size > 5_000
    window.close()


def test_the_dark_theme_paints_the_same_screen(app, tmp_path: Path) -> None:
    apply_theme(app, "dark")
    window = main_window(model(), dataset_label="مجموعة تجريبية", theme_name="dark")
    window.resize(900, 620)
    window.show()
    app.processEvents()
    target = tmp_path / "screen-dark.png"
    assert window.grab().save(str(target))
    assert target.stat().st_size > 5_000
    apply_theme(app, "light")
    window.close()


def test_both_themes_hide_the_scrollbar_arrows() -> None:
    """A default arrow button would paint a white box on the dark theme."""
    for theme in (light_theme(), dark_theme()):
        sheet = stylesheet(theme)
        assert "QScrollBar::add-line" in sheet
        assert "QScrollBar::sub-line" in sheet
        assert sheet.count("0px") >= 2


def test_loading_a_csv_goes_through_columnar_storage_with_a_memory_ceiling(
    tmp_path, monkeypatch
) -> None:
    """The window's own load path writes Parquet to disk and keeps a ceiling on the connection."""
    monkeypatch.setenv(STATE_ENV, str(tmp_path / "state"))
    csv = tmp_path / "moves.csv"
    csv.write_text("id,amount\n" + "\n".join(f"{i},{i * 2}" for i in range(1, 501)), "utf-8")
    _app, window, _facts = build_window(["--check"])
    result = window.load_path(csv, "moves")
    assert result["rows"] == 500
    stored = list((tmp_path / "state" / "storage").rglob("*.parquet"))
    assert stored, "the CSV was not written as Parquet"
    limit = window._model.connection.execute("SELECT current_setting('memory_limit')").fetchone()
    assert limit is not None
    assert limit[0]
    assert window._model.page_stats()["key_paging"] in (0, 1)
    window.close()
