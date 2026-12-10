"""The selected dashboard element is outlined, in both sheets, and nothing covers it."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import duckdb
import pandas as pd
from PySide6.QtWidgets import QApplication

from omni.ui import b_theme
from omni.ui.app import create_app
from omni.ui.grid import DuckTableModel
from omni.ui.shell.dashboard import DashboardScreen

THEME_DIR = Path(b_theme.THEME_DIR)
SHEETS = {
    "light": THEME_DIR / "omnianalyzer-b-light.qss",
    "dark": THEME_DIR / "omnianalyzer-b-dark.qss",
}
SELECTOR = 'QFrame#dashElementFrame[selected="true"]'


@pytest.mark.parametrize("mode", sorted(SHEETS))
def test_the_selected_frame_is_outlined_in_the_sheet_the_window_reads(mode: str) -> None:
    """The rule lived in a template the window never loads, so selection showed nothing."""
    assert SELECTOR in SHEETS[mode].read_text(encoding="utf-8")


@pytest.mark.parametrize("mode", sorted(SHEETS))
def test_the_outline_is_the_accent_colour_of_that_mode(mode: str) -> None:
    tokens = json.loads((THEME_DIR / "tokens.json").read_text(encoding="utf-8"))
    accent = tokens["color"][mode]["accent_primary"]
    sheet = SHEETS[mode].read_text(encoding="utf-8")
    start = sheet.index(SELECTOR)
    rule = sheet[start : sheet.index("}", start)]
    assert accent.lower() in rule.lower()


def model() -> DuckTableModel:
    """A small table, so the dashboard builds its cards and its chart."""
    frame = pd.DataFrame({"city": ["a", "b"], "amount": [1.0, 2.0]})
    connection = duckdb.connect()
    connection.register("src", frame)
    return DuckTableModel(connection, "src")


@pytest.fixture(scope="module", autouse=True)
def app():
    """One application for the whole module."""
    return create_app([])


def test_the_export_buttons_sit_inside_the_card_header(app) -> None:
    """Thirty-pixel buttons in a twenty-eight-pixel band crossed the card's own hairline."""
    board = DashboardScreen(model())
    board.setStyleSheet(b_theme.qss("light"))
    board.resize(1000, 600)
    board.show()
    app.processEvents()

    band = board.chart_card.header_band
    assert band is not None
    for button in (board.export_png_button, board.export_svg_button):
        assert button.geometry().bottom() <= band.height()
