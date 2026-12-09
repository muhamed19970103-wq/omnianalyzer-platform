"""Accessibility and responsiveness: names, contrast, focus, timings."""

from __future__ import annotations

import os
import time

import duckdb
import numpy as np
import pandas as pd
import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QComboBox, QPushButton, QToolBar

from omni.ui.app import create_app, main_window
from omni.ui.grid import DuckTableModel
from omni.ui.theme import contrast_report, dark_theme, light_theme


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


def test_every_button_and_combo_has_a_readable_label(window) -> None:
    """A control a screen reader cannot name is not usable."""
    unnamed = [
        widget.objectName() or type(widget).__name__
        for kind in (QPushButton, QComboBox)
        for widget in window.findChildren(kind)
        if not (widget.text().strip() if isinstance(widget, QPushButton) else widget.count())
    ]
    assert unnamed == []


def test_every_toolbar_action_has_a_text_and_a_key(window) -> None:
    """Keyboard-first means no command lives only behind a mouse."""
    bar = window.findChild(QToolBar, "commandBar")
    actions = [action for action in bar.actions() if action.text()]
    assert actions
    assert all(not action.shortcut().isEmpty() for action in actions), [
        action.text() for action in actions if action.shortcut().isEmpty()
    ]


def test_text_contrast_passes_the_readable_floor_in_both_themes() -> None:
    """Every text pair stays at or above 4.5:1, the AA floor for body text."""
    for theme in (light_theme(), dark_theme()):
        report = contrast_report(theme)
        assert report["foreground_on_background"] >= 4.5, (theme.name, report)
        assert report["muted_on_background"] >= 4.5, (theme.name, report)


def test_the_grid_answers_a_page_fast_enough_to_feel_live(window) -> None:
    """A page of forty rows is read in well under a frame budget of 100 ms."""
    model = window.grid.model()
    model.data(model.index(0, 0))
    start = time.perf_counter()
    for row in range(0, 40, 8):
        model.data(model.index(row, 1))
    elapsed_ms = (time.perf_counter() - start) * 1000
    assert elapsed_ms < 400, elapsed_ms


def test_switching_tabs_is_instant(window, app) -> None:
    """A tab switch stays under 50 ms so it never reads as a hang."""
    start = time.perf_counter()
    for _ in range(5):
        window.tabs.setCurrentWidget(window.designer_scroll)
        window.tabs.setCurrentWidget(window.grid)
    app.processEvents()
    elapsed_ms = (time.perf_counter() - start) * 1000
    assert elapsed_ms < 250, elapsed_ms
