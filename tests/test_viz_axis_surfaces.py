"""The app's dashboard and the exported report label one series the same way (DF-09)."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pandas as pd
import pytest

from omni.viz.axis import axis_ticks
from omni.viz.models import Channel, ChartSpec, DataRef, FieldRef, MarkType
from omni.viz.render import render


def _spec(mark: MarkType) -> ChartSpec:
    return ChartSpec(
        chart_id="axis",
        title_ar="مقارنة",
        title_en="Comparison",
        mark=mark,
        data=DataRef(dataset_id="a", dataset_hash="0" * 64, row_count=3, columns=["x", "y"]),
        encoding={
            Channel.X: FieldRef(field="x", dtype="text"),
            Channel.Y: FieldRef(field="y", dtype="Int64"),
        },
        created_at=datetime.now(UTC),
        provenance_node_id="node:axis",
    )


@pytest.mark.parametrize("tallest", [300, 885, 1234, 97])
@pytest.mark.parametrize("mark", [MarkType.COLUMN, MarkType.BAR])
def test_the_report_axis_is_the_dashboard_axis(
    tallest: int, mark: MarkType, tmp_path: Path
) -> None:
    values = [round(tallest * 0.4), round(tallest * 0.7), tallest]
    frame = pd.DataFrame({"x": ["أ", "ب", "ج"], "y": values})
    result = render(_spec(mark), frame, tmp_path / "axis.png")
    assert list(result.value_ticks) == axis_ticks([float(value) for value in values])
