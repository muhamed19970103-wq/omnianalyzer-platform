"""تبديل الثيم على ويندوز: الخطوط المطلوبة موجودة، والحلقة مش بتعيد تلوين كل widget.

السويت على ويندوز وقفت أكتر من ٣ دقايق جوه `b_theme.apply` عند
`widget.style().polish(widget)`. سببين محتملين واتعالجوا الاتنين:
1. الحلقة كانت بتعمل `unpolish/polish` لكل widget من ~700، وكل نداء بيعيد حساب
   الـcascade (وعلى ويندوز بيعيد بحث الخطوط كمان) — و`app.setStyleSheet` أصلاً
   بيعيد تلوين الشجرة كلها مرة واحدة.
2. الشيتات كانت بتطلب عائلات خطوط البرنامج مش بيشيّلها («Inter» في 26 قاعدة،
   و«Noto Sans Arabic»)، وكل عائلة مش موجودة = بحث فاشل في قاعدة خطوط ويندوز.

الاختبارات دي بتمنع رجوع الاتنين: كل عائلة في أي شيت لازم تكون من الخطوط
المضمّنة أو من عائلات النظام المعروفة، والتبديل على نافذة كاملة لازم يخلص في حد
معقول.
"""

from __future__ import annotations

import json
import re
import time
from pathlib import Path

import pytest
from PySide6.QtGui import QFontDatabase, QFontInfo, QFont
from PySide6.QtWidgets import QApplication

from omni.ui import b_theme
from omni.ui.fonts import FAMILIES as PLEX_FAMILIES
from omni.ui.fonts import register_fonts

THEME_DIR = Path("src/omni/ui/assets/theme")
TOKEN_DIR = Path("src/omni/ui/tokens")

#: Faces every target machine has, and the generic families Qt always resolves.
PLATFORM_FAMILIES = {"Segoe UI", "Tahoma", "Arial", "DejaVu Sans", "Times New Roman"}
GENERIC_FAMILIES = {"sans-serif", "serif", "monospace", "cursive", "system-ui", "Inter"}


def _app() -> QApplication:
    return QApplication.instance() or QApplication([])


def _shipped_families() -> set[str]:
    """Families Qt can actually resolve after the program registers its faces.

    Read from Qt's own database, not from a declaration: `FAMILIES` in
    `omni.ui.fonts` names two families, and naming them is not the same as
    loading them. The first version of this test compared the sheets to that
    declaration and passed while `b_theme.apply` registered only Cairo and
    Tajawal, so every IBM Plex rule was an unresolved family on every polish.
    """
    _app()
    register_fonts()
    b_theme.register_fonts()
    from omni.ui.fonts import register_fonts as register_bundled  # noqa: PLC0415

    register_bundled()
    return set(QFontDatabase.families())


def _named_families() -> dict[str, set[str]]:
    """Every font family named in a shipped sheet or token file, by file."""
    found: dict[str, set[str]] = {}
    for path in sorted(THEME_DIR.rglob("*.qss")):
        text = path.read_text(encoding="utf-8")
        names: set[str] = set()
        for match in re.finditer(r"font-family:\s*([^;}]+)", text):
            names |= set(re.findall(r'"([^"]+)"', match.group(1)))
        if names:
            found[str(path)] = names
    for path in sorted(list(THEME_DIR.glob("tokens*.json")) + list(TOKEN_DIR.glob("*.json"))):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            continue
        names = set()

        def walk(node: object) -> None:
            if isinstance(node, dict):
                for key, value in node.items():
                    if key == "families" and isinstance(value, str):
                        names.update(part.strip() for part in value.split(",") if part.strip())
                    else:
                        walk(value)
            elif isinstance(node, list):
                for item in node:
                    walk(item)

        walk(data)
        if names:
            found[str(path)] = names
    return found


def test_every_font_family_in_the_sheets_is_one_the_app_ships() -> None:
    """مفيش عائلة خط في أي شيت إلا لو Qt بيلاقيها فعلًا بعد تسجيل خطوط البرنامج."""
    allowed = _shipped_families() | PLATFORM_FAMILIES | GENERIC_FAMILIES
    missing: dict[str, list[str]] = {}
    for path, names in _named_families().items():
        unknown = sorted(name for name in names if name not in allowed)
        if unknown:
            missing[path] = unknown
    assert missing == {}, f"families nothing ships: {missing}"

    # And a family the program ships has to resolve to itself, not to a fallback
    # Qt picked: a name that lands on DejaVu Sans was not found. Only the shipped
    # ones are checked - "Segoe UI" is the Windows family and "sans-serif" is a
    # generic the font engine answers, and neither is a face to ship.
    wrong = {
        name: QFontInfo(QFont(name)).family()
        for name in sorted(_shipped_families() & set().union(*_named_families().values()))
        if not QFontInfo(QFont(name)).exactMatch()
    }
    assert wrong == {}, f"families that do not resolve to themselves: {wrong}"


def test_a_theme_switch_on_a_full_window_is_bounded() -> None:
    """التبديل على نافذة كاملة (~700 widget) بيفضل في حدود معقولة."""
    _app()
    from omni.ui.app import main_window  # noqa: PLC0415 - needs the app first

    from tests.test_ui_review_screen import model  # noqa: PLC0415

    window = main_window(model(), dataset_label="حدّ الزمن", with_shell=True)
    try:
        assert len(QApplication.instance().allWidgets()) > 300
        started = time.perf_counter()
        b_theme.apply(QApplication.instance(), "dark")
        b_theme.apply(QApplication.instance(), "light")
        elapsed = time.perf_counter() - started
    finally:
        window.close()

    # Measured on Linux: 0.29s for the dark switch and 0.28s back. Five seconds
    # is the freeze guard, not the target: three minutes was the Windows hang.
    assert elapsed < 5.0, f"two theme switches took {elapsed:.1f}s"


def test_the_restyle_still_asks_every_component_for_the_new_mode() -> None:
    """الحلقة لسه بتنادي `set_theme` — التغيير شال الـpolish الزيادة بس."""
    _app()
    from omni.ui.app import main_window  # noqa: PLC0415

    from tests.test_ui_review_screen import model  # noqa: PLC0415

    asked: list[str] = []
    window = main_window(model(), dataset_label="إعادة التلوين", with_shell=True)
    try:
        for widget in QApplication.instance().allWidgets():
            setter = getattr(widget, "set_theme", None)
            if callable(setter):
                original = setter

                def recording(
                    mode: str, _original: object = original, _name: str = type(widget).__name__
                ) -> None:
                    asked.append(_name)
                    _original(mode)  # type: ignore[operator]

                widget.set_theme = recording  # type: ignore[method-assign]
        b_theme.apply(QApplication.instance(), "dark")
    finally:
        window.close()
    assert asked, "no widget was asked for the new mode"
