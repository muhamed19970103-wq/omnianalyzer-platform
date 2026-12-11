"""A month axis is written the way an Arabic reader says it.

The column's raw ISO string ("2026-10") is not a label: it is the value before
anyone formatted it. These tests read the text the axis actually shows, so a
drawer that formats one chart's months and leaves the rest alone fails here.
"""

from __future__ import annotations

from pathlib import Path

import matplotlib
from tests.factories import chart_spec

from omni.format.numbers import numerals, set_numerals
from omni.viz import render
from omni.viz.models import MarkType, Theme
from omni.viz.shaping import arabic_month

matplotlib.use("Agg")

#: The months every chart in this file is drawn over.
MONTHS = ("2026-10", "2026-11", "2026-12")


def _rows() -> list[dict[str, object]]:
    return [
        {"month": month, "total": float(100 + index * 40)} for index, month in enumerate(MONTHS)
    ]


def test_a_month_axis_is_written_in_arabic(tmp_path: Path) -> None:
    result = render.render(chart_spec(), _rows(), tmp_path / "months.png", strict=False)

    assert result.tick_labels
    shown = " ".join(result.tick_labels)
    for latin in MONTHS:
        assert latin not in shown
    assert arabic_month("2026-10") in shown
    assert arabic_month("2026-11") in shown
    assert arabic_month("2026-12") in shown


def test_a_line_chart_writes_its_months_the_same_way(tmp_path: Path) -> None:
    spec = chart_spec(mark=MarkType.LINE)
    result = render.render(spec, _rows(), tmp_path / "line.png", strict=False)

    shown = " ".join(result.tick_labels)
    assert "2026-10" not in shown
    assert arabic_month("2026-10") in shown


def test_a_full_date_tick_carries_its_day_in_latin_digits(tmp_path: Path) -> None:
    """الشهر بالعربي، واليوم لاتيني: `1 أكتوبر 2026` مش `١ أكتوبر 2026`."""
    rows = [{"month": f"2026-10-{day:02d}", "total": float(day * 10)} for day in range(1, 6)]
    result = render.render(chart_spec(), rows, tmp_path / "days.png", strict=False)

    shown = " ".join(result.tick_labels)
    assert "2026-10-01" not in shown
    assert f"1 {arabic_month('2026-10')}" in shown
    # الفحص على المحارف نفسها مش على دالة بتمشي على مفتاح `NUMERALS`: الدالة
    # بترجّع لاتيني وهي لاتيني، فالشرط القديم كان بيعدّي من غير ما يقيس حاجة.
    arabic_indic = set(range(0x0660, 0x066A)) | set(range(0x06F0, 0x06FA))
    assert not [char for char in shown if ord(char) in arabic_indic]


def test_a_category_axis_is_left_alone(tmp_path: Path) -> None:
    rows = [{"month": name, "total": 10.0} for name in ("القاهرة", "الجيزة")]
    result = render.render(chart_spec(), rows, tmp_path / "places.png", strict=False)

    shown = " ".join(result.tick_labels)
    assert "القاهرة" in shown
    assert "الجيزة" in shown


def test_a_value_axis_is_written_in_the_program_digits(tmp_path: Path) -> None:
    """محور القيم بيتكتب بنفس نظام أرقام البرنامج، مش بصيغة matplotlib.

    العيب اللي الاختبار ده بيحرسه: الرسمة كانت بتطلع «أكتوبر ٢٠٢٦» على المحور
    الأفقي و«5000» على الرأسي من صيغة matplotlib الافتراضية، فالاتنين مش من
    نفس المكان. دلوقتي الاتنين من `omni.format.numbers` (والافتراضي لاتيني).

    النص المتوقع بقى بفاصل آلاف (P13-13): المحور المصدَّر بياخد نفس نداء اللوحة
    `number_text(value, "number", max_places=4)`، فالـ٥٠٠٠ بتتكتب «5,000» زي
    الشاشة بالحرف.
    """
    pairs = (("إيجار", 5000.0), ("رواتب", 3000.0))
    rows = [{"month": name, "total": value} for name, value in pairs]
    result = render.render(chart_spec(), rows, tmp_path / "values.png", strict=False)

    assert result.value_tick_labels
    assert "5,000" in " ".join(result.value_tick_labels)


def test_the_value_axis_follows_the_one_numeral_switch(tmp_path: Path) -> None:
    """المحور بيتبع `NUMERALS`، مش اتجاه الرسم: مفتاح واحد للبرنامج كله."""
    pairs = (("rent", 5000.0), ("payroll", 3000.0))
    rows = [{"month": name, "total": value} for name, value in pairs]
    spec = chart_spec(theme=Theme(direction="ltr"))
    previous = numerals()
    try:
        latin = render.render(spec, rows, tmp_path / "values-latin.png", strict=False)
        assert "5,000" in " ".join(latin.value_tick_labels)
        set_numerals("arabic")
        arabic = render.render(spec, rows, tmp_path / "values-ar.png", strict=False)
        assert "٥,٠٠٠" in " ".join(arabic.value_tick_labels)
    finally:
        set_numerals(previous)
