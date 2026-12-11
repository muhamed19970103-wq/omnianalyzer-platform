"""سطر السبب في شاشة المراجعة: العنوان بيتكتب مرة واحدة في كل الأكواد.

العيب اللي الاختبار ده بيحرسه: كود «مبلغ شاذ» اتصلح، لكن «غير مرحّل» و«خارج
الفترة» كانوا لسه بيقولوا نفس الكلام مرتين: «قيد غير مرحّل — غير مرحّل: …».
"""

from __future__ import annotations

import os

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from omni.ui.shell.review_screen import ReviewItem, ReviewScreen


@pytest.fixture(scope="module", autouse=True)
def app():
    """One application for the whole file."""
    return QApplication.instance() or QApplication([])


@pytest.fixture
def screen():
    return ReviewScreen()


def _line(screen: ReviewScreen, code: str, why: str) -> str:
    return screen._why_text(ReviewItem(row=0, column="المبلغ", code=code, why=why))


def test_the_unposted_reason_does_not_say_it_twice(screen) -> None:
    line = _line(screen, "unposted", "غير مرحّل: الحالة «مسودة»")
    assert line.count("غير مرحّل") == 1, line
    assert "مسودة" in line


def test_the_out_of_period_reason_does_not_say_it_twice(screen) -> None:
    line = _line(screen, "out_of_period", "خارج الفترة: 2026-01-04 بين 2026-01-01 و2026-01-31")
    assert line.count("خارج الفترة") == 1, line
    assert "2026-01-04" in line


def test_the_outlier_reason_is_left_as_the_rule_wrote_it(screen) -> None:
    line = _line(screen, "outlier", "مبلغ شاذ: 51,981.00 والحد 36,490.50")
    assert line == "مبلغ شاذ: 51,981.00 والحد 36,490.50", line


def test_the_duplicate_reason_is_left_as_the_rule_wrote_it(screen) -> None:
    line = _line(screen, "duplicate", "تكرار محتمل: نفس الصف 3")
    assert line.count("تكرار محتمل") == 1, line


def test_a_reason_without_its_own_words_gets_the_title_in_front(screen) -> None:
    line = _line(screen, "missing", "قيمة ناقصة")
    assert line.startswith("خلية ناقصة"), line
    assert line.count("خلية ناقصة") == 1, line
