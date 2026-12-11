"""لا رقم عربي-هندي في أي نص بيترسم في شكل.

المحور اتظبط لـ`2026` والعنوان فضل `٢٠٢٦`، فالرقم الواحد ظهر في الشكل بشكلين.
التست ده بيقفل العيلة كلها: بيترسم كل علامة، وبيتقري **كل نص** اتحط على
الكانفس، ولو فيه محرف واحد في `U+0660–U+0669` أو `U+06F0–U+06F9` بيبقى أحمر.

القراءة من نصوص الشكل مش من البكسل: الصورة مفيهاش ترميز يونيكود يتقري،
و`pytesseract` هنا ناقصه بيانات العربية (`missing=['ara']`). النص اللي بيتقرا
هو نفسه النص اللي بيبقى بكسل، فالتغطية واحدة.
"""

from __future__ import annotations

from pathlib import Path

import matplotlib
import pytest
from matplotlib.text import Text
from tests.factories import chart_spec
from tests.test_viz_golden_images import BUILDERS, GOLDEN_SIZE

from omni.viz import render
from omni.viz.models import Channel, ChartSpec, FieldRef, MarkType

matplotlib.use("Agg")

#: الأرقام العربية-الهندية واللي بعدها بترميز فارسي، كلاهما ممنوع في شكل.
ARABIC_INDIC = set(range(0x0660, 0x066A)) | set(range(0x06F0, 0x06FA))


def _drawn_text(spec, rows, target: Path) -> list[str]:
    """كل نص اتحط على الشكل، قبل ما الشكل يتقفل."""
    seen: list[str] = []

    original_close = render.plt.close

    def _keep_open(*_args: object, **_kwargs: object) -> None:
        for number in render.plt.get_fignums():
            figure = render.plt.figure(number)
            seen.extend(node.get_text() for node in figure.findobj(Text))

    render.plt.close = _keep_open
    try:
        render.render(spec, rows, target, strict=False, size=GOLDEN_SIZE)
    finally:
        render.plt.close = original_close
        render.plt.close("all")
    return seen


@pytest.mark.parametrize("mark", sorted(BUILDERS))
def test_no_arabic_indic_digit_is_drawn_anywhere(mark: str, tmp_path: Path) -> None:
    spec, rows = BUILDERS[mark]()
    drawn = _drawn_text(spec, rows, tmp_path / f"{mark}.png")

    assert drawn, f"{mark}: مفيش نص اتقرا، التست مش بيثبت حاجة"
    guilty = [text for text in drawn if any(ord(char) in ARABIC_INDIC for char in text)]
    assert guilty == [], f"{mark}: أرقام عربية-هندية في: {guilty}"


def test_the_title_is_checked_not_just_the_axis(tmp_path: Path) -> None:
    """العيب اللي اتشاف: العنوان `٢٠٢٦` والمحور `2026` في نفس الصورة."""
    spec, rows = BUILDERS["calendar_heatmap"]()
    drawn = _drawn_text(spec, rows, tmp_path / "calendar.png")

    assert any("أكتوبر" in text and "2026" in text for text in drawn)


#: العلامات اللي بيترسم بيها أغلب الشاشات، كل واحدة ببياناتها.
PLAIN_MARKS = [
    MarkType.COLUMN,
    MarkType.BAR,
    MarkType.LINE,
    MarkType.AREA,
    MarkType.DONUT,
    MarkType.PIE,
]


def _plain(mark: MarkType) -> tuple[ChartSpec, list[dict[str, object]]]:
    rows = [{"month": f"2026-{month:02d}", "total": float(month * 1000)} for month in range(1, 13)]
    extra: dict[str, object] = {}
    if mark in (MarkType.DONUT, MarkType.PIE):
        # القطعة محتاجة اسم وحجم: الاسم في اللون والحجم في المساحة.
        extra["axes"] = []
        extra["encoding"] = {
            Channel.COLOR: FieldRef(field="month", dtype="text"),
            Channel.SIZE: FieldRef(field="total", dtype="money"),
        }
    spec = chart_spec(mark=mark, title_ar="مبيعات 2026 حسب الشهر", **extra)
    return spec, rows


@pytest.mark.parametrize("mark", PLAIN_MARKS, ids=lambda mark: mark.value)
def test_the_plain_marks_draw_no_arabic_indic_digit(mark: MarkType, tmp_path: Path) -> None:
    spec, rows = _plain(mark)
    drawn = _drawn_text(spec, rows, tmp_path / f"{mark.value}.png")

    assert drawn
    guilty = [text for text in drawn if any(ord(char) in ARABIC_INDIC for char in text)]
    assert guilty == [], f"{mark.value}: أرقام عربية-هندية في: {guilty}"
