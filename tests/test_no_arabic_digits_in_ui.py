"""الواجهة بأرقام لاتينية، والحارس بيمنع رجوع العربي-الهندي.

الأرقام العربية-الهندية في حجم صغير بتتقري غلط: «٥٠» في الفوتر اتقريت «٠» على
شاشة حقيقية، والـ٥ دايرة صغيرة والـ٠ نقطة. محمد طلب أرقام لاتينية في كل حاجة:
جداول وكروت وعدادات وفوترات ورسوم. `arabic_digits` بتفضل موجودة للطباعة
والتقارير، لكن مش للواجهة.

الحارس بيمشي على `src/omni/ui` بالـAST: بيفشل لو لقى `arabic_digits` مستوردة
أو مستخدمة، أو أي حرف من ٠ لـ٩ العربي-الهندي جوّه نص. التعليقات مش نصوص
بتتعرض، فمش بتتحاسب.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

from omni.branding import catalog as strings
from omni.ui.components.labels import rows_word
from omni.ui.components.numbers import format_amount, format_number

UI_ROOT = Path(__file__).resolve().parents[1] / "src" / "omni" / "ui"

#: الأرقام العربية-الهندية: ٠ ١ ٢ ٣ ٤ ٥ ٦ ٧ ٨ ٩.
ARABIC_INDIC = re.compile("[\u0660-\u0669]")


def _ui_files() -> list[Path]:
    return sorted(UI_ROOT.rglob("*.py"))


def _docstrings(tree: ast.AST) -> set[int]:
    """عُقد الـdocstring: بتتقرا في الكود، مش بتتعرض على شاشة."""
    marked: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef):
            body = getattr(node, "body", [])
            if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
                marked.add(id(body[0].value))
    return marked


def _strings(tree: ast.AST) -> list[str]:
    """كل النصوص اللي بتتعرض من الملف: ثوابت، وأجزاء f-string، من غير الـdocstring."""
    skip = _docstrings(tree)
    found: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in skip:
            found.append(node.value)
        elif isinstance(node, ast.JoinedStr):
            found.extend(
                part.value
                for part in node.values
                if isinstance(part, ast.Constant) and isinstance(part.value, str)
            )
    return found


def _names(tree: ast.AST) -> set[str]:
    """الأسماء المستوردة والمستخدمة في الملف."""
    used: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            used.update(alias.name for alias in node.names)
        elif isinstance(node, ast.Import):
            used.update(alias.name.split(".")[-1] for alias in node.names)
        elif isinstance(node, ast.Name):
            used.add(node.id)
        elif isinstance(node, ast.Attribute):
            used.add(node.attr)
    return used


def test_the_scan_finds_the_ui_files() -> None:
    """الحارس نفسه: لو المسار اتغيّر، التست بيفشل بدل ما يعدّي على الفاضي."""
    assert len(_ui_files()) > 20


def test_no_ui_file_uses_arabic_digits() -> None:
    """مفيش ملف واجهة بينادي `arabic_digits`، لا مستوردة ولا مستخدمة."""
    offenders = []
    for path in _ui_files():
        tree = ast.parse(path.read_text(encoding="utf-8"))
        if "arabic_digits" in _names(tree):
            offenders.append(str(path.relative_to(UI_ROOT)))
    assert offenders == [], offenders


def test_no_ui_string_shows_an_arabic_indic_digit() -> None:
    """مفيش نص بيتعرض فيه رقم عربي-هندي."""
    offenders: list[str] = []
    for path in _ui_files():
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for text in _strings(tree):
            if ARABIC_INDIC.search(text):
                offenders.append(f"{path.relative_to(UI_ROOT)}: {text[:40]}")
    assert offenders == [], offenders


def test_the_number_helpers_return_latin_digits() -> None:
    """الدوال اللي كل الشاشات بتعدّي عليها بترجّع أرقام لاتينية."""
    assert format_number(1000) == "1,000"
    assert format_amount(1234.5) == "1,234.50"


@pytest.mark.parametrize("count", [1, 2, 3, 11, 50, 1488])
def test_the_row_word_counts_in_latin_digits(count: int) -> None:
    """عدّ الصفوف في الفوتر: لاتيني، ومفيهوش رقم عربي-هندي."""
    assert not ARABIC_INDIC.search(rows_word(count))
    assert str(count) in rows_word(count) or count < 3


def test_no_ui_catalog_word_carries_an_arabic_indic_digit() -> None:
    """ولا كلمة من كتالوج الواجهة فيها رقم عربي-هندي: الكلمة نفسها هي اللي بتتعرض.

    `shell.*` و`components.*` هما اللي بيظهروا على شاشة؛ `report.*` و`fiscal.*`
    للطباعة والتقارير، ومسموح لهم يفضلوا عربي-هندي.
    """
    offenders: list[str] = []
    for locale in strings.LOCALES:
        for key, value in strings.load_catalog(locale).items():
            if key.startswith(("shell.", "components.")) and ARABIC_INDIC.search(value):
                offenders.append(f"{locale}:{key}: {value}")
    assert offenders == [], offenders
