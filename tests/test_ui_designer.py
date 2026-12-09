"""The dashboard designer: drag a chart, edit it, watch the engine redraw."""

from __future__ import annotations

import os
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QMimeData, QPointF, Qt

from omni.ui.app import create_app
from omni.ui.designer import (
    MARK_MIME,
    MARKS,
    ChartEditor,
    ChartGallery,
    DesignerCanvas,
    DesignerPanel,
    FilterPanel,
)
from omni.viz.models import Aggregate, Channel, MarkType


def frame() -> pd.DataFrame:
    """Sixty rows across four categories."""
    rng = np.random.default_rng(5)
    return pd.DataFrame(
        {
            "المنطقة": [f"منطقة {index % 4 + 1}" for index in range(60)],
            "المبلغ": rng.integers(1000, 90000, 60).astype(float),
            "العدد": rng.integers(1, 40, 60),
        }
    )


@pytest.fixture(scope="module")
def app():
    """One application for the module."""
    return create_app([])


class FakeDrop:
    """The part of a drop event the canvas reads."""

    def __init__(self, payload: QMimeData, point: QPointF) -> None:
        """Carry the mime data and the drop position."""
        self._mime = payload
        self._point = point
        self.accepted = False

    def mimeData(self) -> QMimeData:  # noqa: N802 - mirrors Qt
        """What was dragged."""
        return self._mime

    def position(self) -> QPointF:
        """Where it landed."""
        return self._point

    def acceptProposedAction(self) -> None:  # noqa: N802 - mirrors Qt
        """Record that the canvas took the drop."""
        self.accepted = True


@pytest.mark.usefixtures("app")
def test_the_gallery_lists_every_supported_mark() -> None:
    gallery = ChartGallery()
    assert gallery.count() == len(MARKS)
    assert gallery.item(0).data(Qt.ItemDataRole.UserRole) == MARKS[0][0].value


@pytest.mark.usefixtures("app")
def test_a_drop_adds_a_card_of_that_mark() -> None:
    canvas = DesignerCanvas()
    payload = QMimeData()
    payload.setData(MARK_MIME, MarkType.BAR.value.encode())
    event = FakeDrop(payload, QPointF(10, 10))
    canvas.dropEvent(event)  # type: ignore[arg-type]
    assert event.accepted
    assert len(canvas.widgets) == 1
    assert canvas.widgets[0].mark is MarkType.BAR
    assert canvas.selected is canvas.widgets[0]


@pytest.mark.usefixtures("app")
def test_the_editor_draws_a_real_preview() -> None:
    editor = ChartEditor(frame())
    assert editor.last_path is not None
    assert editor.last_path.exists()
    assert editor.last_path.stat().st_size > 5_000


@pytest.mark.usefixtures("app")
def test_changing_the_aggregate_changes_the_spec() -> None:
    editor = ChartEditor(frame())
    editor.aggregate.setCurrentIndex(editor.aggregate.findData("sum"))
    assert editor.spec().encoding[Channel.Y].aggregate is Aggregate.SUM
    editor.mark.setCurrentIndex(editor.mark.findData(MarkType.LINE.value))
    assert editor.spec().mark is MarkType.LINE


@pytest.mark.usefixtures("app")
def test_filters_narrow_the_rows() -> None:
    panel = FilterPanel(frame())
    assert panel.rows_left() == 60
    panel.field.setCurrentText("المبلغ")
    panel.low.setText("20000")
    panel.add_filter()
    assert 0 < panel.rows_left() < 60
    assert len(panel.filters) == 1
    assert panel.listing.count() == 1


def test_a_dropped_card_gets_painted(app) -> None:
    panel = DesignerPanel(frame())
    card = panel.canvas.add_widget(MarkType.COLUMN)
    app.processEvents()
    assert card.picture.pixmap() is not None
    assert not card.picture.pixmap().isNull()


def test_the_designer_renders_to_an_image(app, tmp_path: Path) -> None:
    panel = DesignerPanel(frame())
    panel.resize(1200, 760)
    panel.canvas.add_widget(MarkType.COLUMN)
    panel.show()
    app.processEvents()
    target = tmp_path / "designer.png"
    assert panel.grab().save(str(target))
    assert target.stat().st_size > 10_000
    panel.close()
