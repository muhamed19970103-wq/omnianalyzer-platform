"""عرض الأرقام في عمود الفلوس، بالخط اللي الجدول بيرسم بيه فعلًا.

المحاسب بيقارن المبالغ رأسيًا، فالنقطة العشرية لازم تقع على خط واحد. الرقم
بيترسم في `CellDelegate._paint_words` بخط العنصر عند `font_size("base")` مع
خاصية `tnum`، فالقياس هنا بياخد نفس الخط من نفس الطريق (`create_app` +
`b_theme.apply`)، مش `QFont()` الافتراضي — الافتراضي بيتغيّر حسب مين أنشأ
`QApplication` الأول، وكان بيخلي الاختبار يعدّي لوحده ويفشل بعد اختبار تاني.

الاختبار بيطبع القياس في اللوج (`[metrics]`) عشان اللي يقرا أي فشل على أي
منصة يشوف الأرقام نفسها: المنصة، اسم الخط، مقاسه، وعرض كل خانة.
"""

from __future__ import annotations

import os
import platform
import sys

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QFont, QFontMetricsF
from PySide6.QtWidgets import QApplication

from omni.ui import b_theme
from omni.ui.app import create_app
from omni.ui.components import design


@pytest.fixture(scope="module")
def app():
    """التطبيق بنفس الخط اللي الجدول بيرسم بيه، مش QFont الافتراضي."""
    application = create_app([])
    b_theme.apply(application, "light")
    return application


@pytest.fixture(scope="module")
def money_font(app: QApplication) -> QFont:
    """الخط اللي خانة الرقم بتترسم بيه: خط العنصر + مقاس الأرقام + tnum."""
    font = QFont(app.font())
    font.setPixelSize(int(design.font_size("base")))
    font.setFeature(QFont.Tag("tnum"), 1)
    return font


def test_digit_widths_are_recorded(money_font: QFont) -> None:
    """بنسجّل عرض كل خانة، وبنسجّل هل الخط بيديها عرض واحد.

    ده قياس مش بوابة: خط التطبيق (Tajawal) مش tabular، فالأرقام عروضها مختلفة
    و`tnum` مش بتغيّرها. المحاذاة في عمود الفلوس جاية من المحاذاة لليمين
    (الاختبار `test_ui_grid_pinned_total`)، مش من تساوي عرض الخانة. تساوي
    العرض مطلوب لو هنرسم الأرقام بعرض ثابت في العمود (DF-39).
    """
    metrics = QFontMetricsF(money_font)
    advances = {digit: round(metrics.horizontalAdvance(digit), 3) for digit in "0123456789"}
    widths = set(advances.values())
    report = {
        "platform": platform.platform(),
        "font": money_font.family(),
        "pixel_size": money_font.pixelSize(),
        "tabular": len(widths) == 1,
        "digits": advances,
        "505,000.00": round(metrics.horizontalAdvance("505,000.00"), 3),
        "5,005.00": round(metrics.horizontalAdvance("5,005.00"), 3),
        "dot": round(metrics.horizontalAdvance("."), 3),
        "comma": round(metrics.horizontalAdvance(","), 3),
    }
    # الأرقام هي اللي القرار محتاجها: المنصة، الخط، وعرض كل خانة.
    sys.stdout.write(f"\n[metrics] {report}\n")
    assert all(width > 0 for width in widths), f"font draws no digits: {advances}"


def test_the_money_column_has_a_font_that_draws_numbers(money_font: QFont) -> None:
    """الخط بيرسم الأرقام، ومش خط رموز بيرجّع صفر عرض."""
    assert QFontMetricsF(money_font).horizontalAdvance("0") > 0
