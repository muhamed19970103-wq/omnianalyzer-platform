"""Small multiples reached from the designer, the way a reader reaches them."""

from __future__ import annotations

import os

import pandas as pd
import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from omni.ui.app import create_app
from omni.ui.designer import MARKS, ChartEditor, DesignerPanel
from omni.viz.models import Channel, MarkType


def facet_frame() -> pd.DataFrame:
    """Two regions by two quarters, three months each, one amount per cell."""
    rows = []
    for region_index, region in enumerate(("القاهرة", "الجيزة")):
        for quarter in ("الربع الأول", "الربع الثاني"):
            for month_index, month in enumerate(("يناير", "فبراير", "مارس")):
                rows.append(
                    {
                        "المنطقة": region,
                        "الربع": quarter,
                        "الشهر": month,
                        "المبلغ": float(10 * (region_index + 1) * (month_index + 1)),
                    }
                )
    return pd.DataFrame(rows)


@pytest.fixture(scope="module")
def app():
    """One application for the module."""
    return create_app([])


def test_the_gallery_offers_small_multiples() -> None:
    assert MarkType.SMALL_MULTIPLES in [mark for mark, _label in MARKS]


@pytest.mark.usefixtures("app")
def test_the_editor_builds_a_faceted_spec() -> None:
    editor = ChartEditor(facet_frame())
    editor.x_field.setCurrentText("الشهر")
    editor.mark.setCurrentIndex(editor.mark.findData(MarkType.SMALL_MULTIPLES.value))
    spec = editor.spec()
    assert spec.mark is MarkType.SMALL_MULTIPLES
    assert {spec.encoding[Channel.ROW].field, spec.encoding[Channel.COLUMN].field} == {
        "المنطقة",
        "الربع",
    }
    assert editor.last_path is not None
    assert editor.last_path.stat().st_size > 5_000


def test_a_dropped_small_multiples_card_draws_itself_not_a_bar_fallback(app) -> None:
    panel = DesignerPanel(facet_frame())
    panel.editor.x_field.setCurrentText("الشهر")
    card = panel.canvas.add_widget(MarkType.SMALL_MULTIPLES)
    app.processEvents()
    assert card.picture.pixmap() is not None
    assert not card.picture.pixmap().isNull()
    assert card.picture.toolTip() == ""


def test_without_two_category_columns_the_card_says_so_by_falling_back(app) -> None:
    flat = facet_frame()[["الشهر", "المبلغ"]].drop_duplicates("الشهر")
    panel = DesignerPanel(flat)
    card = panel.canvas.add_widget(MarkType.SMALL_MULTIPLES)
    app.processEvents()
    assert card.picture.toolTip() != ""
