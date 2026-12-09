"""UI automation: real clicks and drops on the assembled screens."""

from __future__ import annotations

import os

import duckdb
import numpy as np
import pandas as pd
import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QMimeData, QPoint, QPointF, Qt
from PySide6.QtGui import QDropEvent
from PySide6.QtTest import QTest

from omni.lineage.graph import LineageGraph
from omni.lineage.models import EdgeRole, LineageEdge, LineageNode, NodeKind
from omni.ui.app import create_app, main_window
from omni.ui.designer import MARK_MIME
from omni.ui.grid import DuckTableModel
from omni.ui.pipeline import PipelinePanel
from omni.ui.theme import light_theme
from omni.viz.models import MarkType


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
    """The real window over an in-memory frame."""
    connection = duckdb.connect()
    connection.register("src", frame())
    window = main_window(DuckTableModel(connection, "src"), dataset_label="تصميم", frame=frame())
    window.show()
    app.processEvents()
    yield window
    window.close()


def test_clicking_the_source_rows_button_fills_the_table(window, app) -> None:
    """The button is the only way in for a mouse user, so a click must work."""
    inspector = window.designer.inspector
    inspector.value.setCurrentText("منطقة 2")
    QTest.mouseClick(inspector.button, Qt.MouseButton.LeftButton)
    app.processEvents()
    shown = [inspector.table.item(row, 0).text() for row in range(inspector.table.rowCount())]
    assert shown == ["منطقة 2"] * 10


def test_dropping_a_mark_adds_a_card(window, app) -> None:
    """A drag from the gallery lands a card on the canvas."""
    canvas = window.designer.canvas
    before = len(canvas.widgets)
    payload = QMimeData()
    payload.setData(MARK_MIME, MarkType.BAR.value.encode())
    event = QDropEvent(
        QPointF(40, 40),
        Qt.DropAction.CopyAction,
        payload,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    canvas.dropEvent(event)
    app.processEvents()
    assert len(canvas.widgets) == before + 1
    assert canvas.widgets[-1].mark is MarkType.BAR


def test_clicking_a_card_points_the_editor_at_it(window, app) -> None:
    """Selecting a tile loads its chart type into the editor."""
    canvas = window.designer.canvas
    first = canvas.add_widget(MarkType.LINE, "الخط", span=4)
    second = canvas.add_widget(MarkType.COLUMN, "العمود", span=4)
    QTest.mouseClick(second, Qt.MouseButton.LeftButton, pos=QPoint(10, 10))
    app.processEvents()
    assert canvas.selected is second
    assert window.designer.editor.mark.currentData() == MarkType.COLUMN.value
    assert first.mark is MarkType.LINE


def test_clicking_a_grid_cell_names_it_in_the_source_viewer(window, app) -> None:
    """The data screen's click path, driven the way a person drives it."""
    grid = window.grid
    grid.resize(900, 500)
    app.processEvents()
    index = grid.model().index(0, 1)
    rect = grid.visualRect(index)
    QTest.mouseClick(grid.viewport(), Qt.MouseButton.LeftButton, pos=rect.center())
    app.processEvents()
    assert grid.currentIndex().row() == 0
    assert "=" in window.cell_label.text()


def test_clicking_a_pipeline_card_selects_that_step(app) -> None:
    """The lineage screen answers a click with the step's own source chain."""
    graph = LineageGraph()
    created = pd.Timestamp("2026-01-01T00:00:00Z").to_pydatetime()
    graph.add_node(
        LineageNode(
            node_id="src",
            kind=NodeKind.SOURCE,
            label="المصدر",
            content_hash="0" * 64,
            created_at=created,
            engine_version="omni-0.1",
        )
    )
    graph.add_node(
        LineageNode(
            node_id="agg",
            kind=NodeKind.OPERATION,
            label="تجميع",
            created_at=created,
            engine_version="omni-0.1",
        )
    )
    graph.add_edge(
        LineageEdge(edge_id="src->agg", from_node="src", to_node="agg", role=EdgeRole.INPUT)
    )
    panel = PipelinePanel(graph, light_theme())
    panel.resize(700, 420)
    panel.show()
    app.processEvents()
    card = panel.scene.cards["agg"]
    point = panel.view.mapFromScene(card.center())
    QTest.mouseClick(panel.view.viewport(), Qt.MouseButton.LeftButton, pos=point)
    app.processEvents()
    assert panel.current_node_id == "agg"
    assert panel.path_to("agg") == ["src", "agg"]
    panel.close()
