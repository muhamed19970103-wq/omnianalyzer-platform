"""The pie and donut marks: slices, legend, the total in the middle, the contract."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest

from omni.viz.models import (
    Channel,
    ChartSpec,
    DataRef,
    FieldRef,
    Integrity,
    MarkType,
)
from omni.viz.render import render

ROWS = [
    {"group": "خام", "amount": 1_742_000.0},
    {"group": "مواد", "amount": 1_040_300.0},
    {"group": "إيجار", "amount": 750_000.0},
    {"group": "بنكي", "amount": 620_000.0},
]


def _spec(mark: MarkType) -> ChartSpec:
    return ChartSpec(
        chart_id="donut-test",
        title_ar="توزيع المصروفات",
        title_en="Expense split",
        mark=mark,
        data=DataRef(
            dataset_id="dataset:test",
            dataset_hash="0" * 64,
            row_count=len(ROWS),
            columns=["group", "amount"],
        ),
        encoding={
            Channel.COLOR: FieldRef(field="group", dtype="text"),
            Channel.SIZE: FieldRef(field="amount", dtype="money"),
        },
        axes=[],
        integrity=Integrity(plotted_row_count=len(ROWS), source_row_count=len(ROWS)),
        created_at=datetime.now(UTC),
        provenance_node_id="node-test",
    )


@pytest.mark.parametrize("mark", [MarkType.PIE, MarkType.DONUT])
def test_every_slice_is_drawn(mark: MarkType, tmp_path: Path) -> None:
    """Four groups draw four wedges, and the file exists with the right size."""
    result = render(_spec(mark), ROWS, tmp_path / "chart.png", size=(3.4, 2.4), dpi=100)
    assert result.marks_drawn == len(ROWS)
    assert result.path.exists()
    assert result.width_px == 340
    assert sum(result.values) == pytest.approx(4_152_300.0)


def test_a_pie_needs_a_slice_and_a_value() -> None:
    """The channel contract is enforced before any drawing happens."""
    spec = _spec(MarkType.DONUT)
    data = spec.model_dump()
    data["encoding"] = {Channel.COLOR: FieldRef(field="group", dtype="text")}
    with pytest.raises(ValueError, match="requires channels"):
        ChartSpec(**data)
