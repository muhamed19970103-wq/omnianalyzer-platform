"""The pie and donut marks: slices, legend, the total in the middle, the contract."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import matplotlib
import pandas as pd
import pytest

matplotlib.use("Agg")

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


def _frame(values: list) -> pd.DataFrame:
    """A pie frame: one label column and one measure column of the given values."""
    return pd.DataFrame({"group": [f"G{index}" for index in range(len(values))], "amount": values})


def _centre_text(frame: pd.DataFrame) -> str:
    """The number the donut writes in the middle of the ring."""
    import matplotlib.pyplot as plt  # noqa: PLC0415 - the backend is set above

    from omni.viz import render  # noqa: PLC0415 - imported after the backend choice

    figure, axes = plt.subplots()
    try:
        render._draw_pie(
            axes,
            frame["group"].tolist(),
            frame["amount"].astype(float).tolist(),
            ["#1f77b4"],
            _spec(MarkType.DONUT),
            donut=True,
            money=render._is_money_column(frame, "amount"),
        )
        texts = [item.get_text() for item in axes.texts if item.get_text()]
        return texts[0]
    finally:
        plt.close(figure)


class TestTheCentreTotalIsTheRealTotal:
    """الرقم في نص الدونات هو إجمالي الشرائح — لو اتقرّب، المجموع مش هيساوي المكتوب.

    العيب المقاس: `f"{round(total):,}"` كان بيطبع مجموع 1,234.56 كـ«1,235»، ومجموع
    1.5 كـ«2». المحاسب بيقارن مجموع الشرائح بالرقم اللي في النص، فأي قرّبان هنا
    بيبان كخطأ حسابي في الشارت.
    """

    def test_a_money_total_keeps_its_cents(self) -> None:
        """1,234.56 تتكتب 1,234.56، والكامل 1,234.00 بمنزلتين زي الفلوس."""
        from omni.viz import render  # noqa: PLC0415 - keeps the helper's imports local

        frame = _frame([Decimal("1000.56"), Decimal("234.00")])
        assert render._is_money_column(frame, "amount") is True
        assert _centre_text(frame) == "1,234.56"

        whole = _frame([Decimal("1000.00"), Decimal("234.00")])
        assert _centre_text(whole) == "1,234.00"

    def test_a_count_total_shows_no_decimal_point(self) -> None:
        """والعدّاد يفضل عدّاد: 1,234 مش 1,234.00."""
        assert _centre_text(_frame([1000, 234])) == "1,234"

    def test_a_total_that_is_not_whole_is_not_rounded_away(self) -> None:
        """مجموع 1.5 يتكتب 1.5، مش 2: الشاشة بتعرض القيمة، مش بتقرّبها لبعيد."""
        assert _centre_text(_frame([0.25, 0.5, 0.75])) == "1.5"
