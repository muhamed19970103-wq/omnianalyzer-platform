"""Every template card draws, and no card shows a library's own words.

The first Windows build pressed «استخدم» on a template and two cards came back
with a pydantic validation dump and a "could not convert string to float" under
it, and a third drew nothing because a heatmap wanted a colour column the table
did not have. The cards are pressed here on a table that has the label column
that broke them.
"""

from __future__ import annotations

import os
from typing import Any

import duckdb
import pandas as pd
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from omni.templates import as_payload
from omni.ui.app import create_app, main_window
from omni.ui.grid import DuckTableModel

FORBIDDEN = ("validation error", "pydantic", "could not convert", "Traceback", "errors.pydantic")


@pytest.fixture(scope="module", autouse=True)
def qt_app() -> Any:
    """One QApplication for every test in this file."""
    return create_app([])


def _frame() -> pd.DataFrame:
    """A table whose first column is a label, which is what broke the cards."""
    return pd.DataFrame(
        {
            "العميل": ["شركة النور", "شركة الأمل", "شركة النور"],
            "المنطقة": ["القاهرة", "الجيزة", "القاهرة"],
            "المبلغ": [100.0, 250.5, 300.0],
            "التاريخ": ["2026-01-01", "2026-01-02", "2026-01-03"],
        }
    )


def _window() -> Any:
    """A real window with the designer and every template the library ships."""
    frame = _frame()
    connection = duckdb.connect()
    connection.register("f", frame)
    connection.execute("CREATE TABLE src AS SELECT * FROM f")
    return main_window(
        DuckTableModel(connection, "src"),
        frame=frame,
        dataset_label="عملاء",
        with_shell=True,
        templates=as_payload(),
    )


def test_every_template_card_draws_an_image() -> None:
    """Each card of each template ends with a picture, not a sentence."""
    window = _window()
    for payload in as_payload():
        count = window.shell.apply_template(payload)
        assert count > 0, payload.get("id")
        cards = window.designer.canvas.widgets
        assert len(cards) == count
        empty = [card.title.text() for card in cards if card.picture.text()]
        assert empty == [], f"{payload.get('id')}: {empty}"
        assert all(card.picture.pixmap() is not None for card in cards)


def test_no_card_shows_a_library_word() -> None:
    """No repr, no traceback, no pydantic URL, in the card or the status line."""
    window = _window()
    for payload in as_payload():
        window.shell.apply_template(payload)
        for card in window.designer.canvas.widgets:
            shown = card.picture.text()
            for word in FORBIDDEN:
                assert word not in shown, f"{payload.get('id')}: {shown}"
        status = window.designer.status_message
        for word in FORBIDDEN:
            assert word not in status, status


def test_a_card_that_drew_another_shape_says_so_on_hover() -> None:
    """The swap from a heatmap to bars is explained, not silent."""
    window = _window()
    payload = next(item for item in as_payload() if item.get("id") == "transaction-risk")
    window.shell.apply_template(payload)
    notes = [card.picture.toolTip() for card in window.designer.canvas.widgets]
    assert any("عمود" in note for note in notes), notes
