"""P1-46: سلسلة فيها خسارة — محور الشاشة ومحور التقرير نفس السلم.

العيب اللي الاختبار ده بيحرسه: ``axis_ticks([-50000, -20000, -100])`` كانت
ترجع ``[0, 0.25, 0.5, 0.75, 1]`` لأن السلم بياخد ``max(values)`` ولو كانت
أقل من أو تساوي صفر بيرجع ``FLAT_TICKS``. ولوحة المعلومات بتنادي عليه من غير
أي شرط، والعمود بيتحسب ``value / ceiling`` — فقيمة سالبة كانت بترسم مستطيل
بارتفاع سالب تحت خط الأساس، ومحورها ٠…١ مش مدى الخسارة.

والتقرير كان بيفرق عن الشاشة على أي سلسلة فيها سالب: الشاشة بتستخدم
``axis_ticks`` دايمًا، والتقرير كان بيستخدمها بس لما ``min >= 0``.

الاختبارات دي بتقارن السطحين على **نفس السلسلة السالبة**، وبتتحقق من هندسة
العمود السالب (الارتفاع موجب والعمود تحت خط الصفر).
"""

from __future__ import annotations

import os
from datetime import UTC, datetime
from pathlib import Path

import pytest

from omni.viz.axis import FLAT_TICKS, axis_ticks
from omni.viz.models import Channel, ChartSpec, DataRef, FieldRef, MarkType
from omni.viz.render import render

#: سلسلة خسائر حقيقية: خسارة كبيرة، ومتوسطة، وواحدة صغيرة.
LOSSES: list[float] = [-50000.0, -20000.0, -100.0]
MIXED: list[float] = [-50000.0, 30000.0, -100.0]


def _report_ticks(values: list[float], target: Path) -> list[float]:
    rows = [{"البند": f"بند {index}", "المبلغ": value} for index, value in enumerate(values)]
    spec = ChartSpec(
        chart_id="p1-46-negative",
        title_ar="خسائر وأرباح",
        title_en="losses and profits",
        mark=MarkType.COLUMN,
        data=DataRef(
            dataset_id="ds-p1-46",
            dataset_hash="0" * 64,
            row_count=len(rows),
            columns=["البند", "المبلغ"],
        ),
        encoding={
            Channel.X: FieldRef(field="البند", dtype="text"),
            Channel.Y: FieldRef(field="المبلغ", dtype="money"),
        },
        created_at=datetime(2026, 12, 11, tzinfo=UTC),
        provenance_node_id="ds-p1-46",
    )
    return list(render(spec, rows, target).value_ticks)


@pytest.mark.parametrize(
    ("name", "values"),
    [("losses", LOSSES), ("mixed", MIXED)],
)
def test_the_report_draws_the_ladder_the_screen_draws(
    name: str, values: list[float], tmp_path: Path
) -> None:
    """الورق والشاشة على نفس السلسلة السالبة: نفس العلامات بالحرف."""
    assert _report_ticks(values, tmp_path / f"p1-46-{name}.png") == [
        float(tick) for tick in axis_ticks(values)
    ]


@pytest.mark.parametrize(
    ("name", "values"),
    [("losses", LOSSES), ("mixed", MIXED)],
)
def test_the_axis_is_not_the_flat_ladder(name: str, values: list[float]) -> None:
    """السلسلة السالبة ما بترجعش ٠…١: دي كانت حالة الخطأ نفسها."""
    assert axis_ticks(values) != list(FLAT_TICKS), name


@pytest.mark.parametrize(
    ("name", "values"),
    [("losses", LOSSES), ("mixed", MIXED)],
)
def test_the_axis_reaches_the_loss_and_carries_zero(name: str, values: list[float]) -> None:
    """أوطى علامة تحت أوطى خسارة، وأعلى علامة فوق أعلى قيمة، والصفر علامة."""
    ticks = axis_ticks(values)
    assert ticks[0] <= min(values), name
    assert ticks[-1] >= max(values)
    assert 0.0 in ticks


def test_a_loss_bar_hangs_below_the_zero_line() -> None:
    """هندسة العمود السالب: الصفر فوق، والخسارة تحته، والارتفاع موجب.

    الشاشة بترسم بـ``_value_y`` (نفس الدالة اللي `paintEvent` بيستخدمها)،
    فالتست بيتحقق من الأرقام اللي بترسم فعلًا مش من صورة.
    """
    from omni.ui.shell.dashboard import _value_y  # noqa: PLC0415 - Qt في موديول الواجهة

    top, base = 22, 386
    low, high = -60000.0, 0.0
    zero_y = _value_y(0.0, low=low, high=high, top=top, base=base)
    small_loss_y = _value_y(-100.0, low=low, high=high, top=top, base=base)
    big_loss_y = _value_y(-50000.0, low=low, high=high, top=top, base=base)
    # الصفر عند أعلى الصندوق لما السلسلة كلها خسائر، والعمود بينزل منه.
    assert zero_y == top
    assert small_loss_y > zero_y
    assert big_loss_y > small_loss_y
    assert base >= big_loss_y
    # كل الأعمدة ارتفاعها موجب: المستطيل بيتقري من bar_top لتحت.
    for value in LOSSES:
        value_y = _value_y(value, low=low, high=high, top=top, base=base)
        assert abs(zero_y - value_y) > 0


def test_the_screen_ladder_comes_from_the_shared_axis() -> None:
    """اللوحة نفسها: `grid_values` هو `axis_ticks` على نفس السلسلة."""
    pytest.importorskip("PySide6")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from omni.ui.app import create_app  # noqa: PLC0415
    from omni.ui.shell.dashboard import BarChart  # noqa: PLC0415

    create_app([])
    chart = BarChart()
    chart.set_series([(f"بند {index}", value) for index, value in enumerate(LOSSES)])
    assert chart.grid_values() == axis_ticks(LOSSES)
