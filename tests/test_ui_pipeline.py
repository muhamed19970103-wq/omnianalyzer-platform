"""The pipeline builder: real lineage nodes drawn right to left."""

from __future__ import annotations

import datetime as dt
import os
from pathlib import Path

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt

from omni.lineage.graph import LineageGraph
from omni.lineage.models import EdgeRole, LineageEdge, LineageNode, NodeKind
from omni.ui.app import create_app
from omni.ui.pipeline import PipelinePanel, layer_depths
from omni.ui.theme import light_theme

NOW = dt.datetime(2026, 12, 8, 9, 0, tzinfo=dt.UTC)


def graph() -> LineageGraph:
    """A four step pipeline: source, two operations, one chart."""
    built = LineageGraph()
    for node in (
        LineageNode(
            node_id="src",
            kind=NodeKind.SOURCE,
            label="مبيعات 10 ملايين صف",
            content_hash="a" * 64,
            created_at=NOW,
            engine_version="0.12.0",
            attributes={"rows": "10000000"},
        ),
        LineageNode(
            node_id="clean",
            kind=NodeKind.OPERATION,
            label="تنظيف وتصفية",
            created_at=NOW,
            engine_version="0.12.0",
            attributes={"sql": "WHERE v > 0"},
        ),
        LineageNode(
            node_id="agg",
            kind=NodeKind.OPERATION,
            label="تجميع حسب المنطقة",
            created_at=NOW,
            engine_version="0.12.0",
            attributes={"sql": "GROUP BY region"},
        ),
        LineageNode(
            node_id="chart",
            kind=NodeKind.CHART,
            label="لوحة المبيعات",
            created_at=NOW,
            engine_version="0.12.0",
        ),
    ):
        built.add_node(node)
    for edge in (
        LineageEdge(edge_id="e1", from_node="src", to_node="clean", role=EdgeRole.INPUT),
        LineageEdge(edge_id="e2", from_node="clean", to_node="agg", role=EdgeRole.INPUT),
        LineageEdge(edge_id="e3", from_node="agg", to_node="chart", role=EdgeRole.OUTPUT),
    ):
        built.add_edge(edge)
    return built


@pytest.fixture(scope="module")
def app():
    """One application for the module."""
    return create_app([])


def test_depths_grow_away_from_the_source() -> None:
    assert layer_depths(graph()) == {"src": 0, "clean": 1, "agg": 2, "chart": 3}


@pytest.mark.usefixtures("app")
def test_the_source_sits_at_the_right_edge() -> None:
    panel = PipelinePanel(graph(), light_theme())
    assert panel.view.layoutDirection() == Qt.LayoutDirection.RightToLeft
    assert panel.scene.cards["src"].left() > panel.scene.cards["chart"].left()
    panel.deleteLater()


@pytest.mark.usefixtures("app")
def test_every_node_becomes_one_card() -> None:
    panel = PipelinePanel(graph(), light_theme())
    assert set(panel.scene.cards) == {"src", "clean", "agg", "chart"}
    panel.deleteLater()


@pytest.mark.usefixtures("app")
def test_selecting_a_step_names_its_source_chain() -> None:
    panel = PipelinePanel(graph(), light_theme())
    panel.select_node("agg")
    assert panel.current_node_id == "agg"
    assert "تجميع حسب المنطقة" in panel.headline.text()
    assert panel.details.toPlainText().endswith(
        "المسار: مبيعات 10 ملايين صف ← تنظيف وتصفية ← تجميع حسب المنطقة"
    )
    panel.deleteLater()


@pytest.mark.usefixtures("app")
def test_the_source_chain_starts_at_the_source() -> None:
    panel = PipelinePanel(graph(), light_theme())
    assert panel.path_to("chart") == ["src", "clean", "agg", "chart"]
    assert panel.path_to("src") == ["src"]
    panel.deleteLater()


def test_the_builder_renders_to_an_image(app, tmp_path: Path) -> None:
    panel = PipelinePanel(graph(), light_theme())
    panel.resize(900, 560)
    panel.show()
    app.processEvents()
    target = tmp_path / "pipeline.png"
    assert panel.grab().save(str(target))
    assert target.stat().st_size > 5_000
    panel.close()
