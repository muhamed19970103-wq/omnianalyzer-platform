"""DF-09: الورقة اللي بتتسلّم للعميل بترسم بنفس سلم اللوحة.

اللوحة (``ui/shell/dashboard.py``) بترسم محور القيم بـ``axis.axis_ticks``.
الورقة المصدَّرة كانت بترسم الأعمدة بس بالسلم المشترك، والخط والمساحة
والنقط كانوا بيرجعوا للسلم المحلي ``_nice_value_ticks``، فالسلسلة الواحدة
كانت بتتقرا برقمين مختلفين: ١٢٣٤ كانت بتطلع ``[500, 1000]`` على الورق
و``[0, 250, 500, 750, 1000, 1250]`` على الشاشة.

السلسلة اللي فيها قيمة سالبة بقت على نفس السلم المشترك كمان بعد P1-46.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest

from omni.viz.axis import axis_ticks
from omni.viz.models import Channel, ChartSpec, DataRef, FieldRef, MarkType
from omni.viz.render import RenderResult, render

#: سلاسل من شغل حقيقي: قصيرة، ومتوسطة، وسلسلة أعلاها فوق آخر علامة، وصغيرة.
SERIES: dict[str, list[float]] = {
    "ثلاث مية": [300.0, 150.0, 220.0, 90.0],
    "تمانية مية وخمسة وتمانين": [885.0, 400.0, 620.0, 310.0],
    "ألف ومتين وأربعة وتلاتين": [1234.0, 500.0, 900.0, 300.0],
    "سبعة وتسعين": [97.0, 40.0, 60.0, 25.0],
}

#: العلامات اللي محورها محور قيم. الأعمدة والشرائط كانت متغطية قبل البند.
MARKS = (MarkType.COLUMN, MarkType.BAR, MarkType.LINE, MarkType.AREA, MarkType.POINT)


def _render(mark: MarkType, values: list[float], target: Path) -> RenderResult:
    rows = [{"الشهر": f"شهر {index}", "المبلغ": value} for index, value in enumerate(values)]
    spec = ChartSpec(
        chart_id="df09-shared-axis",
        title_ar="المبيعات حسب الشهر",
        title_en="sales by month",
        mark=mark,
        data=DataRef(
            dataset_id="ds-df09",
            dataset_hash="0" * 64,
            row_count=len(rows),
            columns=["الشهر", "المبلغ"],
        ),
        encoding={
            Channel.X: FieldRef(field="الشهر", dtype="text"),
            Channel.Y: FieldRef(field="المبلغ", dtype="money"),
        },
        created_at=datetime(2026, 12, 11, tzinfo=UTC),
        provenance_node_id="ds-df09",
    )
    return render(spec, rows, target)


@pytest.mark.parametrize("mark", MARKS, ids=lambda mark: mark.value)
@pytest.mark.parametrize("series", list(SERIES), ids=list(SERIES))
def test_the_exported_axis_is_the_shared_axis(mark: MarkType, series: str, tmp_path: Path) -> None:
    """نفس السلسلة لازم تطلع بنفس العلامات اللي اللوحة بترسمها."""
    values = SERIES[series]
    result = _render(mark, values, tmp_path / f"df09-{mark.value}.png")
    assert list(result.value_ticks) == [float(tick) for tick in axis_ticks(values)]


@pytest.mark.parametrize("mark", MARKS, ids=lambda mark: mark.value)
def test_the_axis_starts_at_zero_and_carries_the_top_tick(mark: MarkType, tmp_path: Path) -> None:
    """المحور بيوصل لأعلى قيمة: ١٢٣٤ بتتقري على ١٢٥٠، مش على محور واقف عند ١٠٠٠.

    آخر علامة لازم تكون فوق أعلى قيمة في السلسلة، وأول علامة صفر: السلسلة
    اللي كلها فوق الصفر ما ينفعش تتقري على محور بيبدأ من ٢٥٠.
    """
    values = SERIES["ألف ومتين وأربعة وتلاتين"]
    result = _render(mark, values, tmp_path / f"df09-range-{mark.value}.png")
    assert result.value_ticks[0] == 0.0
    assert result.value_ticks[-1] >= max(values)


@pytest.mark.parametrize("mark", [MarkType.COLUMN, MarkType.LINE], ids=lambda mark: mark.value)
def test_a_series_with_a_negative_value_reads_the_same_on_both_surfaces(
    mark: MarkType, tmp_path: Path
) -> None:
    """سلسلة فيها سالب: الورق والشاشة على نفس السلم المشترك.

    قبل P1-46 كان الورق بيخرج من السلم المشترك خالص (شرط min >= 0) وياخد
    ``_nice_value_ticks``، فالسلسلة الواحدة كانت بتتقرا بسلّمين. دلوقتي
    ``axis_ticks`` نفسها بتغطي السالب، فالشرط اتشال.
    """
    values = [-500.0, 300.0, -120.0, 800.0]
    result = _render(mark, values, tmp_path / f"df09-negative-{mark.value}.png")
    assert list(result.value_ticks) == [float(tick) for tick in axis_ticks(values)]
    assert min(result.value_ticks) < 0.0
    assert 0.0 in result.value_ticks
