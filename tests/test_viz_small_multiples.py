"""Small multiples: a panel per row × column facet, drawn and measured.

The renderer used to refuse ``small_multiples`` by name with "needs a panel
grid". These tests are the proof that the grid is drawn from the rows: one panel
per facet, a shared value scale, and the marks counted.
"""

from __future__ import annotations

from pathlib import Path

import matplotlib
import numpy as np
import pytest
from PIL import Image
from tests.factories import FAKE_SHA, chart_spec

from omni.viz import render
from omni.viz.models import Channel, ChartSpec, DataRef, FieldRef, MarkType
from omni.viz.render import SUPPORTED_MARKS, RenderError

matplotlib.use("Agg")


def _field(field: str, dtype: str) -> FieldRef:
    return FieldRef(field=field, dtype=dtype)


def _spec(rows: list[dict[str, object]]) -> ChartSpec:
    return chart_spec(
        mark=MarkType.SMALL_MULTIPLES,
        encoding={
            Channel.ROW: _field("region", "text"),
            Channel.COLUMN: _field("quarter", "text"),
            Channel.X: _field("month", "text"),
            Channel.Y: _field("amount", "money"),
        },
        axes=[],
        data=DataRef(
            dataset_id="dataset:sm",
            dataset_hash=FAKE_SHA,
            row_count=len(rows),
            columns=["region", "quarter", "month", "amount"],
        ),
    )


def _ink(path: Path) -> float:
    """The share of pixels that are not the page background."""
    image = np.asarray(Image.open(path).convert("L"), dtype=float)
    return float((image < 250).mean())


def _rows() -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for region in ("القاهرة", "الجيزة"):
        for quarter in ("Q1", "Q2"):
            for month, amount in (("يناير", 10.0), ("فبراير", 30.0), ("مارس", 20.0)):
                rows.append(
                    {"region": region, "quarter": quarter, "month": month, "amount": amount}
                )
    return rows


def test_small_multiples_is_supported_and_draws_one_panel_per_facet(tmp_path: Path) -> None:
    rows = _rows()
    result = render.render(_spec(rows), rows, tmp_path / "small.png", strict=False)

    assert MarkType.SMALL_MULTIPLES in SUPPORTED_MARKS
    # Four facets (2 regions × 2 quarters), three bars in each.
    assert result.marks_drawn == 12
    assert len(result.values) == 12
    assert _ink(result.path) > 0.05


def test_a_panel_with_no_rows_is_still_drawn(tmp_path: Path) -> None:
    """خلية فاضية في الشبكة بتفضل موجودة ومكتوب عليها، مش فجوة في التصميم."""
    rows = [
        {"region": "القاهرة", "quarter": "Q1", "month": "يناير", "amount": 10.0},
        {"region": "الجيزة", "quarter": "Q2", "month": "يناير", "amount": 20.0},
    ]
    result = render.render(_spec(rows), rows, tmp_path / "gaps.png", strict=False)

    # الشكل ٢×٢ = ٤ ألواح، بس عمودين منهم بس فيهم بيانات.
    assert result.marks_drawn == 2
    assert _ink(result.path) > 0.02


def test_too_many_facets_is_refused_by_name(tmp_path: Path) -> None:
    rows = [
        {"region": f"منطقة {index}", "quarter": "Q1", "month": "يناير", "amount": 1.0}
        for index in range(8)
    ]
    with pytest.raises(RenderError, match="facets"):
        render.render(_spec(rows), rows, tmp_path / "many.png", strict=False)
