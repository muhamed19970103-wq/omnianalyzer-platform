"""عمود الحالة بيسع أطول كلمة حالة، مش 90 بكسل ثابتة.

«كشف المبيعات بس» كانت بتطلع «كشف المبيعا…» والعمود اللي جنبه فاضي، فالمراجع
بيشوف كلمة مقصوصة من غير سبب.
"""

from __future__ import annotations

import os

import duckdb
import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QFontMetrics

from omni.branding.catalog import t
from omni.ui.app import create_app, main_window
from omni.ui.grid import DuckTableModel
from omni.ui.shell.cross_source_screen import CrossSourceScreen

LEFT_NAME = "دفتر المبيعات"
RIGHT_NAME = "كشف المبيعات"


@pytest.fixture(scope="module", autouse=True)
def app():
    """تطبيق واحد للملف كله."""
    return create_app([])


@pytest.fixture
def screen():
    """مصدرين بأسماء عربية طويلة، زي اللي في شغل محمد."""
    connection = duckdb.connect()
    connection.execute(f'CREATE TABLE "{LEFT_NAME}" ("رقم الفاتورة" VARCHAR, "المبلغ" DOUBLE)')
    connection.execute(f"INSERT INTO \"{LEFT_NAME}\" VALUES ('F-1', 1000.0)")  # noqa: S608 - الاسم ثابت في الملف
    connection.execute(f'CREATE TABLE "{RIGHT_NAME}" ("رقم الفاتورة" VARCHAR, "المبلغ" DOUBLE)')
    connection.execute(f"INSERT INTO \"{RIGHT_NAME}\" VALUES ('F-1', 750.0)")  # noqa: S608 - الاسم ثابت في الملف
    win = main_window(
        DuckTableModel(connection, LEFT_NAME), dataset_label="مبيعات", with_shell=True
    )
    win.shell.ribbon.button("cross_source").click()
    screen: CrossSourceScreen = win.shell.cross_source
    screen._left.combo.setCurrentText(LEFT_NAME)
    screen._right.combo.setCurrentText(RIGHT_NAME)
    screen._left_amount.combo.setCurrentText("المبلغ")
    screen._right_amount.combo.setCurrentText("المبلغ")
    screen._left_key.combo.setCurrentText("رقم الفاتورة")
    screen._right_key.combo.setCurrentText("رقم الفاتورة")
    screen._run.click()
    assert screen.comparison() is not None, screen.last_error()
    yield screen
    win.close()


def test_the_state_column_fits_the_longest_state_word(screen: CrossSourceScreen) -> None:
    """أطول كلمة حالة بتدخل العمود كاملة، مش مقصوصة."""
    column = next(column for column in screen._table.columns if column.key == "state")
    metrics = QFontMetrics(screen.font())
    longest = max(
        metrics.horizontalAdvance(t("shell.cross_source.state.only_one", source=name))
        for name in (LEFT_NAME, RIGHT_NAME)
    )
    assert column.width >= longest, (column.width, longest)


def test_the_state_column_does_not_eat_the_amount_columns(screen: CrossSourceScreen) -> None:
    """العرض مسقوف: اسم مصدر طويل ما ياخدش الجدول كله."""
    column = next(column for column in screen._table.columns if column.key == "state")
    assert column.width <= 240
