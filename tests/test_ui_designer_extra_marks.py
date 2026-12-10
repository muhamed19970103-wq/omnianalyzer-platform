"""The eight marks the renderer draws reach the designer gallery and draw themselves."""

from __future__ import annotations

import os

import pandas as pd
import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from omni.ui.app import create_app
from omni.ui.designer import MARKS, ChartEditor, DesignerPanel
from omni.viz.models import Channel, MarkType

EIGHT = (
    MarkType.TREEMAP,
    MarkType.SUNBURST,
    MarkType.SANKEY,
    MarkType.NETWORK,
    MarkType.MAP,
    MarkType.RADAR,
    MarkType.CALENDAR_HEATMAP,
    MarkType.BULLET,
)


def wide_frame() -> pd.DataFrame:
    """One table that can feed every one of the eight marks."""
    rows = []
    regions = ("القاهرة", "الجيزة", "الإسكندرية", "أسوان")
    paths = ("مصر/القاهرة", "مصر/الجيزة", "السعودية/الرياض", "السعودية/جدة")
    for index, region in enumerate(regions):
        rows.append(
            {
                "المنطقة": region,
                "المسار": paths[index],
                "من": region,
                "إلى": paths[index].split("/")[0],
                "الإحداثيات": f"{30.0 + index}, {31.0 + index}",
                "الحركة": f"{region}→{paths[index].split('/')[0]}",
                "التاريخ": f"2026-03-0{index + 1}",
                "المبلغ": float(100 * (index + 1)),
            }
        )
    return pd.DataFrame(rows)


@pytest.fixture(scope="module")
def app():
    """One application for the module."""
    return create_app([])


@pytest.mark.parametrize("mark", EIGHT)
def test_the_gallery_offers_every_mark_the_renderer_draws(mark: MarkType) -> None:
    assert mark in [offered for offered, _label in MARKS]


@pytest.mark.usefixtures("app")
@pytest.mark.parametrize(
    ("mark", "category"),
    (
        (MarkType.TREEMAP, "المنطقة"),
        (MarkType.SUNBURST, "المسار"),
        (MarkType.SANKEY, "الحركة"),
        (MarkType.NETWORK, "الحركة"),
        (MarkType.MAP, "الإحداثيات"),
        (MarkType.RADAR, "المنطقة"),
        (MarkType.CALENDAR_HEATMAP, "التاريخ"),
        (MarkType.BULLET, "المنطقة"),
    ),
)
def test_a_dropped_card_draws_its_own_mark_not_a_bar_fallback(app, mark: MarkType, category: str) -> None:
    panel = DesignerPanel(wide_frame())
    panel.editor.x_field.setCurrentText(category)
    card = panel.canvas.add_widget(mark)
    app.processEvents()
    assert card.picture.pixmap() is not None
    assert not card.picture.pixmap().isNull()
    assert card.picture.toolTip() == "", f"{mark.value} fell back to a bar chart"


def test_a_map_without_coordinates_says_why_instead_of_drawing_a_bar(app) -> None:
    frame = wide_frame().drop(columns=["الإحداثيات"])
    panel = DesignerPanel(frame)
    card = panel.canvas.add_widget(MarkType.MAP)
    app.processEvents()
    assert card.picture.toolTip() != ""


def test_a_flow_column_without_a_target_says_why(app) -> None:
    """The renderer's own rule: 'source→target' on the column, or a colour target."""
    frame = wide_frame().drop(columns=["الحركة", "المسار", "إلى"])
    panel = DesignerPanel(frame)
    panel.editor.x_field.setCurrentText("من")
    card = panel.canvas.add_widget(MarkType.SANKEY)
    app.processEvents()
    assert card.picture.toolTip() != ""
