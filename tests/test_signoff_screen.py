"""شاشة الخبراء: محمد يضيف ويعدّل ويوقف من غير ملف ولا أمر.

الاختبار بيمشي من الشاشة نفسها: يكتب اسمًا في الخانة، يضغط الزرار، يعدّل الاسم
في الجدول، ويقفل المفتاح — وكل مرة بيتأكد إن الملف اللي البرنامج بيقراه اتغيّر،
وإن البوابة اللي بترفض/بتقبل التسجيل بتقرا نفس الملف.
"""

from __future__ import annotations

import importlib.util
import os
import shutil
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QPushButton

from omni.assurance import reviewers as registry
from omni.assurance.reviewers import load_reviewers
from omni.branding.catalog import t
from omni.ui.app import create_app, main_window
from omni.ui.grid import DuckTableModel
from omni.ui.shell.reviewers_screen import ACTIVE_COLUMN, NAME_COLUMN, ReviewersScreen

ROOT = Path(__file__).resolve().parents[1]


def _gate() -> ModuleType:
    """بوابة A9 من ملفها، عشان الشاشة والبوابة يتجرّبوا على نفس القاعدة."""
    spec = importlib.util.spec_from_file_location("gate", ROOT / "tests" / "test_signoff_gate.py")
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module", autouse=True)
def app():  # type: ignore[no-untyped-def]
    """تطبيق واحد للملف كله، بلا شاشة."""
    return create_app([])


@pytest.fixture
def screen(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> ReviewersScreen:
    """شاشة على نسخة مؤقتة، والقارئ الافتراضي بيشاور عليها."""
    path = tmp_path / "reviewers.json"
    shutil.copy(registry.shipped_path(), path)
    monkeypatch.setattr(registry, "default_path", lambda: path)
    monkeypatch.setattr(registry, "user_path", lambda: path)
    widget = ReviewersScreen(path)
    yield widget
    widget.close()


def _signed_record(tmp_path: Path, name: str, reference: str) -> Path:
    """تسجيل حزمة موقّع، عشان البوابة تحكم عليه."""
    body = (ROOT / "docs" / "signoff" / "audit-benford.md").read_text(encoding="utf-8")
    signed = (
        body.replace("- **الحالة:** unreviewed", "- **الحالة:** reviewed")
        .replace("- **راجعها:** —", f"- **راجعها:** {name}")
        .replace("- **معرّف المراجع:** —", f"- **معرّف المراجع:** {reference}")
        .replace("- **تاريخ المراجعة:** —", "- **تاريخ المراجعة:** 2026-12-11")
    )
    path = tmp_path / "audit-benford.md"
    path.write_text(signed, encoding="utf-8")
    return path


def test_the_screen_opens_on_the_three_names() -> None:
    """الشاشة بتبدأ بالقايمة اللي محمد قالها، مش بقايمة فاضية."""
    widget = ReviewersScreen()
    try:
        assert widget.names() == ("خبير مثال أ", "خبير مثال ب", "خبير مثال ج")
        assert widget.table.rowCount() == 3
    finally:
        widget.close()


def test_adding_from_the_screen_writes_the_file_and_the_gate_accepts_it(
    screen: ReviewersScreen, tmp_path: Path
) -> None:
    """إضافة من الواجهة: تظهر في الجدول، تتكتب في الملف، والباب بيفتح لها."""
    screen.name_field.edit.setText("أحمد فتحي")
    screen.name_en_field.edit.setText("Ahmed Fathy")
    screen.add_button.click()
    assert "أحمد فتحي" in screen.names()
    assert screen.table.rowCount() == 4
    added = [entry for entry in load_reviewers().reviewers if entry.name_ar == "أحمد فتحي"]
    assert len(added) == 1
    record = _signed_record(tmp_path, "أحمد فتحي", added[0].id)
    _gate().check_record(record, "audit-benford", "audit")


def test_editing_the_name_in_the_table_keeps_the_id(
    screen: ReviewersScreen, tmp_path: Path
) -> None:
    """تعديل الاسم في مكانه: الملف بيتغيّر، والمعرّف زي ما هو، والتسجيل يفضل مقبولًا."""
    row = 2
    screen.table.item(row, ACTIVE_COLUMN).setCheckState(Qt.CheckState.Checked)
    screen.table.item(row, NAME_COLUMN).setText("خبير مثال ج")
    reloaded = load_reviewers()
    assert reloaded.require("reviewer-example-three").name_ar == "خبير مثال ج"
    record = _signed_record(tmp_path, "خبير مثال ج", "reviewer-example-three")
    _gate().check_record(record, "audit-benford", "audit")


def test_switching_a_reviewer_off_makes_the_gate_refuse_their_record(
    screen: ReviewersScreen, tmp_path: Path
) -> None:
    """إيقاف الخبير: المفتاح بيتقفل، والسجل الموقّع بيه بيترفض لحد ما يتوقّع من غيره."""
    screen.table.item(1, ACTIVE_COLUMN).setCheckState(Qt.CheckState.Checked)
    screen.table.item(1, ACTIVE_COLUMN).setCheckState(Qt.CheckState.Unchecked)
    assert load_reviewers().require("reviewer-example-two").active is False
    record = _signed_record(tmp_path, "خبير مثال ب", "reviewer-example-two")
    with pytest.raises(AssertionError, match="deactivated"):
        _gate().check_record(record, "audit-benford", "audit")


def test_a_blank_name_from_the_screen_is_refused_and_nothing_is_written(
    screen: ReviewersScreen,
) -> None:
    """اسم فاضي: رسالة على الخانة، ومافيش صف جديد ولا كتابة على القرص."""
    before = (screen.path or registry.default_path()).read_text(encoding="utf-8")
    screen.name_field.edit.setText("  ")
    screen.add_button.click()
    assert screen.table.rowCount() == 3
    assert screen.name_field.error.isVisible() or screen.name_field.error.text()
    assert (screen.path or registry.default_path()).read_text(encoding="utf-8") == before


@pytest.fixture
def shell_window() -> Iterator[Any]:
    """النافذة الكاملة بالشل، عشان التاب والتنقّل يتجرّبوا زي ما المستخدم بيشوفهم."""
    duckdb = pytest.importorskip("duckdb")
    pandas = pytest.importorskip("pandas")
    frame = pandas.DataFrame({"القيد": ["J1"], "المدين": [1.0], "الدائن": [1.0]})
    connection = duckdb.connect()
    connection.register("src", frame)
    window = main_window(DuckTableModel(connection, "src"), dataset_label="قيود", with_shell=True)
    yield window
    window.close()


def _tab_titles(window: Any) -> list[str]:
    """عناوين التابات في الشريط، بالترتيب اللي المستخدم شايفه."""
    return [window.tabs.tabText(index) for index in range(window.tabs.count())]


def test_the_reviewers_screen_has_a_tab_in_the_strip(shell_window: Any) -> None:
    """التاب موجود بعنوانه — من غير التاب الشاشة موجودة ومحدش يقدر يوصلها."""
    assert t("shell.reviewers.title") in _tab_titles(shell_window)


def test_the_tab_opens_the_reviewers_screen_with_the_three_names(shell_window: Any) -> None:
    """الضغط على التاب بيفتح شاشة الخبراء نفسها، وفيها التلات أسماء."""
    titles = _tab_titles(shell_window)
    shell_window.tabs.setCurrentIndex(titles.index(t("shell.reviewers.title")))
    widget = shell_window.tabs.currentWidget()
    assert isinstance(widget, ReviewersScreen)
    assert widget.names() == ("خبير مثال أ", "خبير مثال ب", "خبير مثال ج")
    assert widget.table.rowCount() == 3


def test_the_side_nav_entry_opens_the_same_tab(shell_window: Any) -> None:
    """عنصر التنقّل الجانبي بيوصل لنفس التاب، مش لشاشة تانية."""
    links = [
        button
        for button in shell_window.shell.side_nav.findChildren(QPushButton)
        if button.objectName() == "NavLink" and button.text() == t("shell.reviewers.title")
    ]
    assert links, "مفيش عنصر تنقّل للخبراء"
    links[0].click()
    assert isinstance(shell_window.tabs.currentWidget(), ReviewersScreen)
