"""ترتيب صفوف المقارنة: الفروق الأول والأكبر مطلقًا في الأول.

المراجع بيفتح الشاشة يدوّر على الفرق. الجدول لازم يحطّ الفرق الكبير فوق،
والصفوف المتطابقة في الآخر، ويسمح له يغيّر الترتيب بالضغط على رأس العمود.
"""

from __future__ import annotations

import os

import duckdb
import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest

from omni.ui.app import create_app, main_window
from omni.ui.grid import DuckTableModel
from omni.ui.shell.cross_source_screen import CrossSourceScreen

#: نفس الفاتورة من مصدرين. الأرقام مختارة عشان ترتيب الفرق المطلق يختلف عن
#: ترتيب رقم الفاتورة وترتيب القيمة نفسها، فأي ترتيب غلط بيبان.
LEFT = [
    ("F-1", 51981.00),
    ("F-2", 1234567.89),
    ("F-3", 900.00),
    ("F-4", 250.75),
]
RIGHT = [
    ("F-1", 51981.00),
    ("F-2", 1234567.00),
    ("F-3", 1000.00),
    ("F-5", 400.00),
]

#: الفروق: F-5 = -400.00 · F-4 = +250.75 · F-3 = -100.00 · F-2 = +0.89 · F-1 = 0.00
EXPECTED = ["F-5", "F-4", "F-3", "F-2", "F-1"]


@pytest.fixture(scope="module", autouse=True)
def app():
    """تطبيق واحد للملف كله."""
    return create_app([])


@pytest.fixture
def screen():
    """مصدرين فيهم نفس الفواتير، والفروق بينهم على مستويات مختلفة."""
    connection = duckdb.connect()
    connection.execute('CREATE TABLE "دفتر المبيعات" ("رقم الفاتورة" VARCHAR, "المبلغ" DOUBLE)')
    for key, amount in LEFT:
        connection.execute('INSERT INTO "دفتر المبيعات" VALUES (?, ?)', [key, amount])
    connection.execute('CREATE TABLE "كشف المبيعات" ("رقم الفاتورة" VARCHAR, "المبلغ" DOUBLE)')
    for key, amount in RIGHT:
        connection.execute('INSERT INTO "كشف المبيعات" VALUES (?, ?)', [key, amount])
    win = main_window(
        DuckTableModel(connection, "دفتر المبيعات"), dataset_label="مبيعات", with_shell=True
    )
    win.shell.ribbon.button("cross_source").click()
    screen: CrossSourceScreen = win.shell.cross_source
    screen._left.combo.setCurrentText("دفتر المبيعات")
    screen._right.combo.setCurrentText("كشف المبيعات")
    screen._left_amount.combo.setCurrentText("المبلغ")
    screen._right_amount.combo.setCurrentText("المبلغ")
    screen._left_key.combo.setCurrentText("رقم الفاتورة")
    screen._right_key.combo.setCurrentText("رقم الفاتورة")
    # زرار «قارن» هو اللي بيرسم الصفوف، زي ما محمد بيدوسه.
    screen._run.click()
    assert screen.comparison() is not None, screen.last_error()
    yield screen
    win.close()


def _shown(screen: CrossSourceScreen) -> list[str]:
    """الفاتورة اللي في كل صف، بالترتيب اللي على الشاشة."""
    return [row[0] for row in screen._table.rows]


def test_the_largest_difference_comes_first_and_the_equal_rows_last(
    screen: CrossSourceScreen,
) -> None:
    """الافتراضي: -400.00 ثم +250.75 ثم -100.00 ثم +0.89 ثم المتطابق."""
    assert _shown(screen) == EXPECTED


def test_the_sign_does_not_decide_the_order_only_the_size(screen: CrossSourceScreen) -> None:
    """-400.00 قبل +250.75: الفرق الأكبر مطلقًا فوق، والإشارة مش ترتيب."""
    order = _shown(screen)
    assert order.index("F-5") < order.index("F-4")
    assert order.index("F-3") < order.index("F-2")


def test_clicking_a_header_still_changes_the_order(screen: CrossSourceScreen) -> None:
    """الترتيب الافتراضي مش قفل: رأس العمود بيرتّب زي الأول."""
    header = screen._table.view.horizontalHeader()
    keys = [column.key for column in screen._table.columns]
    section = keys.index("key")
    point = QPoint(header.sectionViewportPosition(section) + header.sectionSize(section) // 2, 5)
    QTest.mouseClick(header.viewport(), Qt.MouseButton.LeftButton, pos=point)
    assert _shown(screen) == ["F-1", "F-2", "F-3", "F-4", "F-5"]
