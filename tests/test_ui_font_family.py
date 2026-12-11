"""البرنامج كله بخط واحد: Tajawal على الشاشة وفي الرسوم.

العيب اللي الاختبار ده بيمسكه: شاشة بـCairo ورسم بـTajawal معناها إن رقم واحد
بيتقرا بشكلين — والمحاسب بيقارن الرسم بالجدول. وأسوأ من كده إن في Cairo الـ«٥»
بتتقري صفر على حجم صغير.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from matplotlib.font_manager import FontProperties
from PySide6.QtGui import QFont, QFontInfo

from omni.ui import b_theme
from omni.ui.app import create_app
from omni.viz import render as render_module

UI = Path(__file__).resolve().parents[1] / "src" / "omni" / "ui"
THEME = UI / "assets" / "theme"

#: عائلات موجودة مع البرنامج (ملفاتها جواه)، وعائلات نظام مسموح بيها كبديل
#: لاتيني، وأسماء عامة بيفهمها Qt.
SHIPPED = {"Tajawal", "IBM Plex Sans", "IBM Plex Sans Arabic"}
SYSTEM = {"Segoe UI", "Inter"}
GENERIC = {"sans-serif", "serif", "monospace"}

DECLARATION = re.compile(r"font-family\s*:\s*([^;}]+)")


def _declared_families() -> list[tuple[str, list[str]]]:
    found: list[tuple[str, list[str]]] = []
    for path in sorted(UI.rglob("*.qss")):
        for match in DECLARATION.finditer(path.read_text(encoding="utf-8")):
            names = [item.strip().strip('"').strip("'") for item in match.group(1).split(",")]
            found.append((str(path.relative_to(UI)), [name for name in names if name]))
    return found


def test_the_sheets_ask_for_a_face_the_program_ships() -> None:
    declarations = _declared_families()
    assert declarations, "no font-family declaration found: the sheets changed shape"
    unknown = [
        (sheet, name)
        for sheet, names in declarations
        for name in names
        if name not in SHIPPED | SYSTEM | GENERIC
    ]
    assert unknown == [], unknown


def test_cairo_is_not_asked_for_any_more() -> None:
    """Cairo لسه في الشنطة كبديل، بس ممنوع يرجع كخط مطلوب بالاسم."""
    asked = [(sheet, names) for sheet, names in _declared_families() if "Cairo" in names]
    assert asked == [], asked


def test_the_app_font_in_the_tokens_is_tajawal() -> None:
    for name in ("tokens.json", "tokens.final.json"):
        data = json.loads((THEME / name).read_text(encoding="utf-8"))
        assert data["typography"]["family"]["primary"] == "Tajawal", name


def test_the_screen_asks_for_tajawal_first() -> None:
    for name in ("omnianalyzer-b-light.qss", "omnianalyzer-b-dark.qss"):
        text = (THEME / name).read_text(encoding="utf-8")
        first = DECLARATION.search(text)
        assert first is not None, name
        assert first.group(1).split(",")[0].strip().strip('"') == "Tajawal", name


def test_the_chart_font_and_the_screen_font_are_the_same_family() -> None:
    """رقم واحد لازم يتقري بنفس الشكل في الجدول وفي الرسم."""
    chart_family = FontProperties(fname=str(render_module.BUNDLED_ARABIC_FONT)).get_name()
    assert chart_family == "Tajawal"


def test_qt_resolves_tajawal_exactly(app) -> None:
    """مش بس الاسم في الورقة: Qt لازم يلاقي الخط فعلًا، مش يستبدله.

    الورقة بتطلب Tajawal، فلو الملف مش مسجّل في Qt الاسم بيتبدّل بخط تاني
    والاختبار اللي فوق هيعدّي وهو مش شايف حاجة.
    """
    b_theme.apply(app, "light")
    assert "Tajawal" in b_theme.register_fonts()
    assert QFontInfo(QFont("Tajawal")).exactMatch()
    assert app.font().family() == "Tajawal"


@pytest.fixture(scope="module")
def app():
    """One application for the module."""
    return create_app([])
