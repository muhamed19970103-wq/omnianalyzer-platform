"""P13-13 / P1-46: علامات محور القيم على الورق بنفس شكلها على الشاشة.

اللوحة بترسم أرقام محور القيم بـ``number_text(value, "number", max_places=4)``
من ``omni.format.numbers``. الورقة المصدَّرة كانت بتستدعي نفس الدالة بمعاملات
تانية، فالسلسلة الواحدة كانت بتتقرا بشكلين: ``1000`` على الورق و``1,000`` على
الشاشة، و``0.2`` مقابل ``0.20``. الفرق في الشكل بس، مش في القيمة.

الاختبار بيمر على الـ١٦ حالة اللي في خطة البند: ٤ سلاسل × (فلوس/رقم) ×
(أرقام لاتينية/عربية).
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import pytest

from omni.format import numbers
from omni.format.numbers import number_text
from omni.viz.models import Channel, ChartSpec, DataRef, FieldRef, MarkType
from omni.viz.render import RenderResult, render

#: نفس السلاسل اللي البند اتقاس عليها.
SERIES: dict[str, list[float]] = {
    "300": [300.0, 150.0, 220.0, 90.0],
    "885": [885.0, 400.0, 620.0, 310.0],
    "1234": [1234.0, 500.0, 900.0, 300.0],
    "97": [97.0, 40.0, 60.0, 25.0],
}

DTYPES = ("money", "number")


@pytest.fixture(params=["latin", "arabic"])
def numerals(request: pytest.FixtureRequest) -> Iterator[str]:
    """نظام الأرقام زي ما المستخدم ظابطه، وبيترجع زي ما كان بعد الاختبار."""
    previous = numbers.numerals()
    numbers.set_numerals(request.param)
    try:
        yield request.param
    finally:
        numbers.set_numerals(previous)


def _render(dtype: str, values: list[float], target: Path) -> RenderResult:
    rows = [{"الشهر": f"شهر {index}", "المبلغ": value} for index, value in enumerate(values)]
    spec = ChartSpec(
        chart_id="p13-13-axis-labels",
        title_ar="المبيعات حسب الشهر",
        title_en="sales by month",
        mark=MarkType.COLUMN,
        data=DataRef(
            dataset_id="ds-p13-13",
            dataset_hash="0" * 64,
            row_count=len(rows),
            columns=["الشهر", "المبلغ"],
        ),
        encoding={
            Channel.X: FieldRef(field="الشهر", dtype="text"),
            Channel.Y: FieldRef(field="المبلغ", dtype=dtype),
        },
        created_at=datetime(2026, 12, 11, tzinfo=UTC),
        provenance_node_id="ds-p13-13",
    )
    return render(spec, rows, target)


@pytest.mark.parametrize("series", list(SERIES), ids=list(SERIES))
@pytest.mark.parametrize("dtype", DTYPES)
def test_the_exported_axis_prints_what_the_app_prints(
    series: str, dtype: str, numerals: str, tmp_path: Path
) -> None:
    """الورق بيطبع نفس نص علامات الشاشة، بنفس نداء اللوحة بالحرف."""
    result = _render(dtype, SERIES[series], tmp_path / f"p13-13-{dtype}-{numerals}.png")
    expected = [number_text(tick, "number", max_places=4) for tick in result.value_ticks]
    assert list(result.value_tick_labels) == expected


@pytest.mark.parametrize("numerals", ["latin"], indirect=True)
def test_a_four_digit_tick_carries_the_thousands_separator(numerals: str, tmp_path: Path) -> None:
    """١٢٥٠ على الورق بتتكتب 1,250 زي الشاشة، مش 1250."""
    assert numerals == "latin"
    result = _render("money", SERIES["1234"], tmp_path / "p13-13-separator.png")
    four_digit = [label for label in result.value_tick_labels if len(label) >= 4]
    assert "1,250" in result.value_tick_labels
    assert all("," in label for label in four_digit), result.value_tick_labels
