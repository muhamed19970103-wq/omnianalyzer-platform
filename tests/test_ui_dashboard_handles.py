"""A selected element carries a grip, and dragging it changes that element's width."""

from __future__ import annotations

import os

import duckdb
import pandas as pd
import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QApplication

from omni.ui.app import create_app
from omni.ui.grid import DuckTableModel
from omni.ui.shell.dashboard import DashboardScreen


def model() -> DuckTableModel:
    """Two cities, so the dashboard has cards and a chart to lay out."""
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
    """A dashboard in edit mode, shown so its widgets have real geometry."""
    board = DashboardScreen(model())
    board.resize(1000, 560)
    board.show()
    board.edit_switch.setChecked(True)
    QApplication.instance().processEvents()
    yield board
    board.close()


def send(widget, kind, x: float, y: float, buttons) -> None:
    """One mouse event at a point inside the widget, the way Qt delivers it."""
    local = QPointF(x, y)
    global_point = QPointF(widget.mapToGlobal(QPoint(int(x), int(y))))
    event = QMouseEvent(
        kind,
        local,
        global_point,
        Qt.MouseButton.LeftButton,
        buttons,
        Qt.KeyboardModifier.NoModifier,
    )
    QApplication.sendEvent(widget, event)


def test_a_selected_card_carries_a_grip_in_edit_mode(screen) -> None:
    screen.select_element(screen.element_frames[0])
    QApplication.instance().processEvents()

    handle = screen.resize_handle(screen.element_frames[0])
    assert handle is not None
    assert handle.isVisible()


def test_dragging_the_grip_widens_the_card_it_belongs_to(screen) -> None:
    frame = screen.element_frames[0]
    screen.select_element(frame)
    QApplication.instance().processEvents()
    handle = screen.resize_handle(frame)
    slot = screen.card_slots[0]
    before = slot.width()

    send(handle, QEvent.Type.MouseButtonPress, 4.0, 4.0, Qt.MouseButton.LeftButton)
    send(handle, QEvent.Type.MouseMove, 84.0, 4.0, Qt.MouseButton.LeftButton)
    send(handle, QEvent.Type.MouseButtonRelease, 84.0, 4.0, Qt.MouseButton.NoButton)
    QApplication.instance().processEvents()

    assert slot.width() > before + 40


def test_the_grip_is_not_there_outside_edit_mode(screen) -> None:
    screen.select_element(screen.element_frames[0])
    screen.edit_switch.setChecked(False)
    QApplication.instance().processEvents()

    handle = screen.resize_handle(screen.element_frames[0])
    assert handle is None or not handle.isVisible()


def test_a_card_cannot_be_dragged_below_a_usable_width(screen) -> None:
    frame = screen.element_frames[0]
    screen.select_element(frame)
    QApplication.instance().processEvents()
    handle = screen.resize_handle(frame)
    slot = screen.card_slots[0]

    send(handle, QEvent.Type.MouseButtonPress, 4.0, 4.0, Qt.MouseButton.LeftButton)
    send(handle, QEvent.Type.MouseMove, -4000.0, 4.0, Qt.MouseButton.LeftButton)
    send(handle, QEvent.Type.MouseButtonRelease, -4000.0, 4.0, Qt.MouseButton.NoButton)
    QApplication.instance().processEvents()

    assert slot.width() >= screen.MIN_ELEMENT_WIDTH
