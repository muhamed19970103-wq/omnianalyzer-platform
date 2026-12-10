"""The keyboard workflow: every command reachable without a mouse."""

from __future__ import annotations

import os

import duckdb
import numpy as np
import pandas as pd
import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QGuiApplication
from PySide6.QtTest import QTest

from omni.ui.app import create_app, main_window
from omni.ui.grid import DuckTableModel


def frame() -> pd.DataFrame:
    """Forty rows with Arabic column names."""
    rng = np.random.default_rng(7)
    return pd.DataFrame(
        {
            "المنطقة": [f"منطقة {index % 4 + 1}" for index in range(40)],
            "المبلغ": rng.integers(5_000, 90_000, 40).astype(float),
        }
    )


@pytest.fixture(scope="module")
def app():
    """One application for the module."""
    return create_app()


@pytest.fixture
def window(app):
    """A window over an in-memory frame."""
    connection = duckdb.connect()
    connection.register("src", frame())
    model = DuckTableModel(connection, "src")
    window = main_window(model, dataset_label="تصميم", frame=frame())
    window.show()
    app.processEvents()
    yield window
    window.close()


def action_for(window, text: str):
    """The toolbar action carrying one command, found by its label."""
    for action in window.findChildren(QAction):
        if action.text() == text:
            return action
    raise AssertionError(f"no action labelled {text}")


def test_ctrl_three_is_bound_and_opens_the_design_tab(window, app) -> None:
    action = action_for(window, "تبويب التصميم")
    assert action.shortcut().toString() == "Ctrl+3"
    action.trigger()
    app.processEvents()
    assert window.tabs.currentWidget() is window.designer_scroll


def test_ctrl_one_returns_to_the_data_tab(window, app) -> None:
    window.tabs.setCurrentWidget(window.designer_scroll)
    action = action_for(window, "تبويب البيانات")
    assert action.shortcut().toString() == "Ctrl+1"
    action.trigger()
    app.processEvents()
    # تبويب البيانات بقى كارت التصميم اللي جواه الجدول، مش الجدول لوحده.
    assert window.tabs.currentWidget() is window.data_card
    assert window.data_card.isAncestorOf(window.grid)


def test_ctrl_f_puts_the_cursor_in_the_catalog_search(window, app) -> None:
    QTest.keyClick(window, Qt.Key.Key_F, Qt.KeyboardModifier.ControlModifier)
    app.processEvents()
    assert window.catalog_filter.hasFocus()


def test_typing_in_the_catalog_search_hides_the_other_columns(window, app) -> None:
    window.catalog_filter.setText("المبلغ")
    app.processEvents()
    root = window.catalog.topLevelItem(0)
    visible = [
        root.child(index).text(0)
        for index in range(root.childCount())
        if not root.child(index).isHidden()
    ]
    assert visible == ["المبلغ"]


def test_ctrl_shift_c_copies_the_selected_cell(window, app) -> None:
    window.grid.setCurrentIndex(window.grid.model().index(0, 0))
    app.processEvents()
    QTest.keyClick(
        window,
        Qt.Key.Key_C,
        Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier,
    )
    app.processEvents()
    assert QGuiApplication.clipboard().text() != ""
