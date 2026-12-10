"""A sunburst shows branches: a child keeps its parent's colour, branches differ."""

from __future__ import annotations

import os

import pandas as pd
import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("matplotlib")

from matplotlib.figure import Figure

from omni.ui.app import create_app
from omni.ui.designer import DesignerPanel
from omni.viz.marks_extra import draw_sunburst
from omni.viz.models import MarkType

PATHS = ("مصر/القاهرة", "مصر/الجيزة", "السعودية/الرياض", "السعودية/جدة")
COLOURS = ("#1F4E79", "#C0504D", "#9BBB59", "#8064A2")


def frame() -> pd.DataFrame:
    """Two branches, two children each."""
    return pd.DataFrame(
        [{"المسار": path, "المبلغ": float(100 * (index + 1))} for index, path in enumerate(PATHS)]
    )


@pytest.fixture(scope="module")
def app():
    """One application for the module."""
    return create_app([])


@pytest.mark.usefixtures("app")
def test_each_branch_keeps_one_colour_across_its_rings() -> None:
    panel = DesignerPanel(frame())
    panel.editor.x_field.setCurrentText("المسار")
    base = panel._base_spec()
    assert base is not None
    spec = base.model_copy(update={"mark": MarkType.SUNBURST})
    spec = spec.model_copy(
        update={"encoding": {**spec.encoding, **panel.editor.mark_encoding(MarkType.SUNBURST)}}
    )
    axes = Figure().add_subplot(111)
    drawn, _plotted, labels = draw_sunburst(axes, frame(), spec, COLOURS)
    assert drawn == len(labels) == 6  # فرعين + أربع أبناء

    colour_of = {
        label: patch.get_facecolor() for patch, label in zip(axes.patches, labels, strict=True)
    }
    assert colour_of["مصر"] == colour_of["مصر/القاهرة"] == colour_of["مصر/الجيزة"]
    assert colour_of["السعودية"] == colour_of["السعودية/الرياض"] == colour_of["السعودية/جدة"]
    # الحلقتين مكانوش لون واحد: ده كان العيب — قرص واحد بلا تقسيم.
    assert colour_of["مصر"] != colour_of["السعودية"]
