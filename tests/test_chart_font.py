"""خط الرسم: Tajawal، وبيغطي اللي الشاشة بتكتبه، وأوزانه من العيلة نفسها.

العيب اللي الاختبارات دي بتحرسه: في IBM Plex Sans Arabic الـ«٥» العربية دايرة
والـ«٠» نقطة، فـ«٥٪» و«٠٪» بيتقروا نفس الحاجة على حجم تسمية — وده رقم غلط في
تقرير مالي. الخط اتغيّر لـTajawal، والاختبارات دي بتتأكد إن التغيير ما كسرش
حاجة: اللاتيني والأرقام والعلامات لسه بتترسم، والأوزان من العيلة نفسها مش من
خط تاني ولا ميل صناعي.
"""

from __future__ import annotations

import warnings

import matplotlib
import matplotlib.pyplot as plt
import numpy as np
import pytest
from matplotlib.font_manager import FontProperties, findfont

from omni.viz import render as render_module

matplotlib.use("Agg")

#: السطر اللي لازم يترسم كله: عربي + لاتيني + أرقام + علامات.
MIXED = "sales invoice dataset:audit ٥٠٥ ٥٠٠ ٥٪ 12.5% 1,234.50 — ."


def _missing_glyphs(text: str, weight: str = "normal") -> set[str]:
    """الرموز اللي الخط مش لاقيها، من تحذيرات matplotlib نفسها."""
    figure = plt.figure(figsize=(8, 1), dpi=150)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        figure.text(
            0.01,
            0.4,
            text,
            fontproperties=FontProperties(family=_families(), weight=weight),
            fontsize=14,
        )
        figure.canvas.draw()
    plt.close(figure)
    return {
        str(warning.message) for warning in caught if "missing from font" in str(warning.message)
    }


def _families() -> list[str]:
    return list(render_module._arabic_font().get_family())


def test_the_chart_font_is_the_bundled_tajawal() -> None:
    assert render_module.BUNDLED_ARABIC_FONT.name == "Tajawal-Regular.ttf"
    assert render_module.BUNDLED_ARABIC_FONT.is_file()


@pytest.mark.parametrize("weight", ["normal", "bold"])
def test_latin_arabic_digits_and_marks_all_have_a_glyph(weight: str) -> None:
    """أسماء الملفات والأعمدة لاتينية، والواجهة عربية: الاتنين في نفس السطر."""
    assert _missing_glyphs(MIXED, weight) == set()


def test_the_five_and_the_zero_do_not_share_a_shape() -> None:
    """السبب اللي غيّرنا الخط: «٥» و«٠» لازم يبانوا حرفين مختلفين.

    بيتقاس على حبر الرمزين: لو الاتنين نقطة، عرض حبرهم واحد تقريبًا.
    """

    def ink_width(character: str) -> int:
        figure = plt.figure(figsize=(1, 1), dpi=300)
        figure.text(
            0.5,
            0.5,
            character,
            fontproperties=FontProperties(family=_families()),
            fontsize=40,
            ha="center",
            va="center",
        )
        figure.canvas.draw()
        buffer = np.asarray(figure.canvas.buffer_rgba())[:, :, 0]
        plt.close(figure)
        columns = np.where((buffer < 160).any(axis=0))[0]
        return int(columns.max() - columns.min() + 1) if len(columns) else 0

    five, zero = ink_width("٥"), ink_width("٠")
    assert zero > 0, (five, zero)
    assert five > zero * 2, (five, zero)


@pytest.mark.parametrize(
    ("weight", "expected"),
    [("normal", "Tajawal-Regular.ttf"), ("bold", "Tajawal-Bold.ttf")],
)
def test_each_weight_resolves_inside_the_family(weight: str, expected: str) -> None:
    chosen = findfont(FontProperties(family=_families(), weight=weight))
    assert chosen.endswith(expected), chosen


@pytest.mark.parametrize("weight", ["medium", "semibold"])
def test_a_weight_the_family_lacks_maps_to_its_nearest(weight: str) -> None:
    """Tajawal عنده Regular وBold بس: الوزن الناقص يروح لأقرب وزن موجود.

    الأهم إنه ما يروحش لخط تاني ولا لميل صناعي.
    """
    chosen = findfont(FontProperties(family=_families(), weight=weight))
    assert chosen.endswith(("Tajawal-Regular.ttf", "Tajawal-Bold.ttf")), chosen
