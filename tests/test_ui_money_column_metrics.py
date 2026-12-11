"""عرض الأرقام في عمود الفلوس: كل خانة بنفس العرض، مهما كان الخط.

المحاسب بيقارن المبالغ رأسيًا، فالنقطة العشرية لازم تقع على خط واحد. ده مش
بيتحقّق إلا لو كل الأرقام في الخط ليها نفس عرض الخانة. الخاصية `tnum` بتعمل
كده لما الخط يدعمها، والخط اللي ما بيدعمهاش بيرجّع أرقام بعروض مختلفة والنقطة
بتنزلق بكسر بكسل.

الاختبار بيفشل لو الأرقام مش متساوية العرض، **وطباعة القياسات بتظهر في اللوج**
عشان اللي يقرا الفشل يعرف الأرقام على المنصة اللي وقعت، مش يتخيّلها.
"""

from __future__ import annotations

import platform
import sys

import pytest
from PySide6.QtGui import QFont, QFontMetricsF
from PySide6.QtWidgets import QApplication


@pytest.fixture(scope="module")
def metrics() -> QFontMetricsF:
    application = QApplication.instance() or QApplication([])
    assert application is not None
    font = QFont()
    font.setFeature(QFont.Tag("tnum"), 1)
    return QFontMetricsF(font)


def test_every_digit_is_the_same_width(metrics: QFontMetricsF) -> None:
    """الخانات العشرة بنفس العرض، وإلا النقطة العشرية مش هتتحاذى."""
    advances = {digit: round(metrics.horizontalAdvance(digit), 3) for digit in "0123456789"}
    report = {
        "platform": platform.platform(),
        "font": QFont().family(),
        "point_size": QFont().pointSizeF(),
        "digits": advances,
        "505,000.00": round(metrics.horizontalAdvance("505,000.00"), 3),
        "5,005.00": round(metrics.horizontalAdvance("5,005.00"), 3),
        "dot": round(metrics.horizontalAdvance("."), 3),
        "comma": round(metrics.horizontalAdvance(","), 3),
    }
    # pytest shows captured stdout when this fails, and the numbers are what the
    # decision needs: the platform, the font, and the width of every digit.
    sys.stdout.write(f"\n[metrics] {report}\n")
    widths = set(advances.values())
    assert len(widths) == 1, f"digits are not equal width on this platform: {advances}"


def test_the_money_column_has_a_font_that_draws_numbers(metrics: QFontMetricsF) -> None:
    """الخط بيرسم الأرقام، ومش خط رموز بيرجّع صفر عرض."""
    assert metrics.horizontalAdvance("0") > 0
