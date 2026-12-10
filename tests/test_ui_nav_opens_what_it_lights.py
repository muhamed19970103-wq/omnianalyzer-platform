"""التاب اللي بيضيء لازم يفتح الشاشة اللي هو بيقول عليها.

العيب اللي الاختبار ده بيحرسه: خريطتين للتنقّل — واحدة بتضوّي التاب والتانية
بتفتح الشاشة — فتاب يضيء والشاشة اللي بتظهر حاجة تانية.
"""

from __future__ import annotations

import os

import duckdb
import pandas as pd
import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QPushButton

from omni.ui.app import create_app, main_window
from omni.ui.grid import DuckTableModel


@pytest.fixture(scope="module", autouse=True)
def app():
    """تطبيق واحد للملف كله."""
    return create_app([])


@pytest.fixture
def shell():
    """نافذة كاملة على جدول صغير."""
    frame = pd.DataFrame({"القيد": ["J1", "J2"], "المدين": [100.0, 50.0], "الدائن": [100.0, 50.0]})
    connection = duckdb.connect()
    connection.register("src", frame)
    win = main_window(DuckTableModel(connection, "src"), dataset_label="قيود", with_shell=True)
    yield win.shell
    win.close()


def _links(shell) -> dict[str, QPushButton]:
    """زرارات التاب بالاسم اللي المستخدم شايفه."""
    return {
        button.text(): button
        for button in shell.side_nav.findChildren(QPushButton)
        if button.objectName() == "NavLink"
    }


def test_every_built_destination_opens_its_own_screen(shell) -> None:
    window = shell.window
    opened: dict[str, str] = {}

    for label, button in _links(shell).items():
        button.click()
        widget = window.tabs.currentWidget()
        if shell.side_nav.current():
            opened[label] = type(widget).__name__

    assert opened["الرئيسية"] == "HomeScreen"
    assert opened["اللوحات"] == "DashboardScreen"
    # تبويب البيانات بقى كارت التصميم اللي جواه الجدول، فالنوع اللي بيفتح هو الكارت.
    assert opened["الجداول والتحليل"] == "Card"
    assert window.data_card.isAncestorOf(window.grid)
    assert opened["الاستيراد"] == "ImportScreen"
    assert opened["الفحص والضمان"] == "AssuranceScreen"
    assert opened["الخبراء المعتمدون"] == "ReviewersScreen"


def test_the_nav_and_the_tab_agree(shell) -> None:
    window = shell.window

    for label, button in _links(shell).items():
        button.click()
        if not shell.side_nav.current():
            continue
        screen = shell._nav_screens()[shell.side_nav.current()]
        assert window.tabs.currentWidget() is screen, f"«{label}» بيضيء ويفتح شاشة تانية"


def test_a_destination_with_no_screen_is_not_in_the_bar_at_all(shell) -> None:
    """زر بيدوس وما بيعملش حاجة أسوأ من زر مش موجود."""
    labels = set(_links(shell))

    assert "الضرائب" not in labels
    assert "التقارير" not in labels
    assert labels == {
        "الرئيسية",
        "اللوحات",
        "الجداول والتحليل",
        "الاستيراد",
        "الفحص والضمان",
        # The approved-reviewers screen has a screen behind it, so it is a destination
        # the bar may carry. Measured 2026-12-11: this set stayed at five when the
        # destination was added and the bar became six, so the guard failed on the
        # count rather than on a destination with no screen.
        "الخبراء المعتمدون",
    }
