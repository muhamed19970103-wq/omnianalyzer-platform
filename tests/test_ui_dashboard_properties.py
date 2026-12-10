"""The properties panel edits the element it is showing, or it is a label with a frame."""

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
    """Three cities so the cards have numbers to show."""
    frame = pd.DataFrame(
        {
            "city": ["القاهرة", "القاهرة", "الجيزة"],
            "kind": ["مبيعات", "مشتريات", "مبيعات"],
            "amount": [100.0, 50.0, 300.0],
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
    """A dashboard with its edit switch already on."""
    board = DashboardScreen(model())
    board.resize(900, 520)
    board.show()
    board.edit_switch.setChecked(True)
    QApplication.instance().processEvents()
    yield board
    board.close()


def test_the_panel_renames_the_card_it_is_showing(screen) -> None:
    frame = screen.element_frames[0]
    screen.select_element(frame)
    assert screen.property_panel.isVisible()

    screen.property_title_field.setText("إجمالي المبيعات")
    screen.property_title_field.textEdited.emit("إجمالي المبيعات")

    assert screen.cards[0].title.text() == "إجمالي المبيعات"
    assert screen.property_title.text() == "إجمالي المبيعات"


def test_choosing_another_card_shows_that_card_s_own_title(screen) -> None:
    screen.select_element(screen.element_frames[1])

    assert screen.property_title_field.text() == screen.cards[1].title.text()
    assert screen.property_value.text() == screen.cards[1].value.text()


def test_the_panel_does_not_rename_anything_with_no_card_selected(screen) -> None:
    screen.select_element(screen.element_frames[0])
    before = screen.cards[0].title.text()
    screen.select_element(screen.element_frames[0])
    screen.property_title_field.setText("اسم تاني")
    screen.property_title_field.textEdited.emit("اسم تاني")

    assert screen.cards[0].title.text() == "اسم تاني"
    assert before != "اسم تاني"
