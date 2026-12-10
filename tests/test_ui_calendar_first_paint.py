"""A dropped calendar heatmap paints on the first drop, without a warning."""

from __future__ import annotations

import logging
import os

import pandas as pd
import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from omni.ui.app import create_app
from omni.ui.designer import DesignerPanel, first_date_column
from omni.viz.models import MarkType


def frame() -> pd.DataFrame:
    """A table whose first column is a name and whose fourth is a day."""
    return pd.DataFrame(
        {
            "المنطقة": ["القاهرة", "الجيزة", "أسوان", "الإسكندرية"],
            "المسار": ["مصر/القاهرة", "مصر/الجيزة", "مصر/أسوان", "مصر/الإسكندرية"],
            "المبلغ": [100.0, 200.0, 300.0, 400.0],
            "التاريخ": ["2026-03-01", "2026-03-02", "2026-03-03", "2026-03-04"],
        }
    )


@pytest.fixture(scope="module")
def app():
    """One application for the module."""
    return create_app([])


def test_the_date_column_is_found_by_its_values_not_its_name() -> None:
    assert first_date_column(frame()) == "التاريخ"
    assert first_date_column(frame().drop(columns=["التاريخ"])) == ""


@pytest.mark.usefixtures("app")
def test_a_dropped_calendar_heatmap_paints_itself_on_the_first_drop(caplog) -> None:
    """The editor opens on the first column whatever it holds; the drop has to fix that."""
    panel = DesignerPanel(frame())
    assert panel.editor.x_field.currentText() == "المنطقة"  # العمود الأول مش تاريخ
    with caplog.at_level(logging.WARNING):
        card = panel.canvas.add_widget(MarkType.CALENDAR_HEATMAP)
    assert card.picture.toolTip() == "", "الكارت وقع على رسم عمود بدل التقويم"
    assert panel.editor.x_field.currentText() == "التاريخ"
    assert not [record for record in caplog.records if "could not draw" in record.getMessage()]


@pytest.mark.usefixtures("app")
def test_the_editor_preview_repaints_to_the_dropped_mark() -> None:
    """المعاينة كانت بتفضل على الرسم اللي اترسم وقت بناء اللوحة."""
    panel = DesignerPanel(frame())
    before = panel.editor.preview.pixmap()
    card = panel.canvas.add_widget(MarkType.CALENDAR_HEATMAP)
    after = panel.editor.preview.pixmap()
    assert card.picture.toolTip() == ""
    assert panel.editor.spec().mark is MarkType.CALENDAR_HEATMAP
    assert after is not None
    assert not after.isNull()
    assert before is None or before.cacheKey() != after.cacheKey()
