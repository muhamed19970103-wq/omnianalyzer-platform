"""Parameters, saved designs, a new pipeline step, the box highlight, the queue."""

from __future__ import annotations

import json
import os
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
import pytest
from PIL import Image

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QTableWidgetItem

from omni.lineage.graph import LineageGraph
from omni.lineage.models import LineageNode, NodeKind
from omni.ui.app import create_app, main_window
from omni.ui.designer import PARAMETER_MIN, DesignerPanel
from omni.ui.grid import DuckTableModel
from omni.ui.inspector import highlight_pixmap
from omni.ui.pipeline import PipelinePanel
from omni.ui.review import find_review_items
from omni.ui.theme import light_theme
from omni.viz.models import MarkType
from omni.viz.render import RenderError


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


@pytest.mark.usefixtures("app")
def test_a_parameter_bounds_the_rows_the_canvas_draws() -> None:
    """A parameter is only real if it changes what the chart shows."""
    panel = DesignerPanel(frame())
    assert len(panel._rows()) == 40
    panel.filters.add_parameter()
    panel.filters.parameter_table.setItem(0, 0, QTableWidgetItem(PARAMETER_MIN))
    panel.filters.parameter_table.setItem(0, 1, QTableWidgetItem("50000"))
    rows = panel._rows()
    assert rows
    assert all(row["المبلغ"] >= 50_000 for row in rows)
    assert len(rows) < 40
    assert panel.filters.parameters() == {PARAMETER_MIN: 50_000.0}


@pytest.mark.usefixtures("app")
def test_a_design_survives_a_save_and_a_load(tmp_path: Path) -> None:
    """A saved design comes back card for card, filter for filter."""
    panel = DesignerPanel(frame())
    panel.canvas.add_widget(MarkType.COLUMN, "العمود", span=4)
    panel.canvas.add_widget(MarkType.BAR, "الشريط", span=6)
    panel.filters.add_parameter()
    panel.filters.parameter_table.setItem(0, 1, QTableWidgetItem("20000"))
    target = panel.save_design(tmp_path / "design.json")
    saved = json.loads(target.read_text(encoding="utf-8"))
    assert saved["version"] == 1
    assert [card["mark"] for card in saved["cards"]] == ["column", "bar"]
    assert saved["parameters"] == {PARAMETER_MIN: 20_000.0}

    fresh = DesignerPanel(frame())
    assert fresh.load_design(target) == 2
    assert [card.mark for card in fresh.canvas.widgets] == [MarkType.COLUMN, MarkType.BAR]
    assert fresh.canvas.widgets[1].span == 6
    assert fresh.design() == saved


@pytest.mark.usefixtures("app")
def test_a_design_from_another_version_is_refused(tmp_path: Path) -> None:
    """A design written by a newer build must not be half-loaded."""
    target = tmp_path / "design.json"
    target.write_text(json.dumps({"version": 99, "cards": []}), encoding="utf-8")
    with pytest.raises(ValueError, match="نسخة تصميم غير مدعومة"):
        DesignerPanel(frame()).load_design(target)


def test_a_step_added_from_the_panel_joins_the_lineage() -> None:
    """Adding a step must change the graph, not only the picture."""
    graph = LineageGraph()
    graph.add_node(
        LineageNode(
            node_id="src",
            kind=NodeKind.SOURCE,
            label="المصدر",
            content_hash="0" * 64,
            created_at=pd.Timestamp("2026-01-01T00:00:00Z").to_pydatetime(),
            engine_version="omni-0.1",
        )
    )
    panel = PipelinePanel(graph, light_theme())
    before = graph.node_count
    node_id = panel.add_step("تنظيف")
    assert graph.node_count == before + 1
    assert graph.has(node_id)
    assert node_id in panel.scene.cards
    assert panel.path_to(node_id) == ["src", node_id]


@pytest.mark.usefixtures("app")
def test_the_highlight_box_sits_on_the_chosen_category() -> None:
    """The box comes from the renderer, so it cannot drift from the bars."""
    panel = DesignerPanel(frame())
    panel.canvas.add_widget(MarkType.COLUMN, "العمود", span=4)
    found = panel.highlight_source("منطقة 1")
    assert found is not None
    path, box = found
    assert path.exists()
    # الإطار لازم يقع جوه الصورة اللي اترسمت فعلًا، مش جوه مقاس محفوظ هنا:
    # مقاس الرسم بيتحدد في المحرك بالبوصة والنقطة، والاختبار بيقيس الصورة.
    with Image.open(path) as drawn:
        width, height = drawn.size
    assert 0 <= box[0] < box[2] <= width
    assert 0 <= box[1] < box[3] <= height
    plain = highlight_pixmap(str(path), (0, 0, 0, 0))
    marked = highlight_pixmap(str(path), box)
    assert plain.toImage() != marked.toImage()
    assert panel.highlight_source("لا يوجد") is None


def test_the_review_queue_reports_only_what_the_data_shows() -> None:
    """A null cell is a review item; a full row is not."""
    data = pd.DataFrame({"المنطقة": ["أ", None, "ج"], "المبلغ": [1.0, 2.0, None]})
    connection = duckdb.connect()
    connection.register("src", data)
    model = DuckTableModel(connection, "src", row_numbers=False)
    items = find_review_items(model)
    assert (1, "المنطقة", "قيمة ناقصة") in items
    assert (2, "المبلغ", "قيمة ناقصة") in items
    assert len(items) == 2


@pytest.mark.usefixtures("app")
def test_accepting_a_review_item_takes_it_out_of_the_queue(app) -> None:
    """The decision is recorded and the queue shrinks."""
    data = pd.DataFrame({"المنطقة": ["أ", None], "المبلغ": [1.0, 2.0]})
    connection = duckdb.connect()
    connection.register("src", data)
    model = DuckTableModel(connection, "src", row_numbers=False)
    window = main_window(model, dataset_label="ناقص")
    window.show()
    app.processEvents()
    assert window.review.count() == 1
    window.review.setCurrentRow(0)
    window.accept_review_item()
    assert window.review.count() == 0
    assert window.accepted_items == [(1, "المنطقة", "قيمة ناقصة")]
    window.close()


@pytest.mark.usefixtures("app")
def test_the_appearance_command_really_repaints(app) -> None:
    """A toolbar command that does nothing is worse than an absent one."""
    data = pd.DataFrame({"المنطقة": ["أ", "ب"], "المبلغ": [1.0, 2.0]})
    connection = duckdb.connect()
    connection.register("src", data)
    window = main_window(DuckTableModel(connection, "src"), dataset_label="مظهر")
    window.show()
    app.processEvents()
    before = app.styleSheet()
    assert window.toggle_theme() == "dark"
    assert app.styleSheet() != before
    assert window.toggle_theme() == "light"
    window.close()


@pytest.mark.usefixtures("app")
def test_a_card_that_cannot_draw_says_so_without_an_exception(monkeypatch) -> None:
    """A blank tile hides a failure, and an exception's text is not a message.

    The first Windows build printed the exception itself in the tile, so this
    test requires a sentence and forbids the machinery behind it.
    """
    panel = DesignerPanel(frame())
    card = panel.canvas.add_widget(MarkType.COLUMN, "العمود", span=4)

    def explode(*_args: object, **_kwargs: object) -> object:
        raise RuntimeError("could not convert string to float: 'أ'")

    monkeypatch.setattr("omni.ui.designer.render", explode)
    panel._paint(card)
    text = card.picture.text()
    assert text, "the tile went blank instead of saying why"
    for leak in ("could not convert", "RuntimeError", "Traceback", "validation error"):
        assert leak not in text
    assert panel.status_message == text


def test_a_renderer_reason_written_for_the_reader_is_kept(monkeypatch) -> None:
    """Our own renderer's Arabic sentence is what the user should see."""
    panel = DesignerPanel(frame())
    card = panel.canvas.add_widget(MarkType.COLUMN, "العمود", span=4)

    def refuse(*_args: object, **_kwargs: object) -> object:
        raise RenderError("لا توجد بيانات كافية")

    monkeypatch.setattr("omni.ui.designer.render", refuse)
    panel._paint(card)
    assert card.picture.text() == "لا توجد بيانات كافية"


@pytest.mark.usefixtures("app")
def test_a_loaded_design_keeps_the_cell_each_card_sat_in(tmp_path: Path) -> None:
    """Restoring a design must not reshuffle the layout."""
    panel = DesignerPanel(frame())
    first = panel.canvas.add_widget(MarkType.COLUMN, "العمود", span=4)
    second = panel.canvas.add_widget(MarkType.BAR, "الشريط", span=6, row=2, column=3)
    target = panel.save_design(tmp_path / "layout.json")
    fresh = DesignerPanel(frame())
    fresh.load_design(target)
    assert [(card.row, card.column) for card in fresh.canvas.widgets] == [
        (first.row, first.column),
        (second.row, second.column),
    ]
