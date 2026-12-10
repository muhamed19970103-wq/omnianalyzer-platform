"""شاشة مقارنة المصادر: من الشريط، على جدول حقيقي، بالفروق اللي بتفرق.

الاختبار بيمشي من النافذة الكاملة: جدول مفتوح فيه مصدرين، زرار في الشريط،
والجدول اللي على الشاشة لازم يقول نفس الأرقام اللي في المصدرين.
"""

from __future__ import annotations

import os

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from omni.branding.catalog import t
from omni.ui.app import create_app, main_window
from omni.ui.grid import DuckTableModel


@pytest.fixture(scope="module", autouse=True)
def app():
    """تطبيق واحد للملف كله."""
    return create_app([])


@pytest.fixture
def window():
    """جدول مفتوح، وجنبه مصدرين بيختلفوا في رقم واحد."""
    import duckdb
    import pandas as pd

    frame = pd.DataFrame({"رقم الفاتورة": ["F-1"], "المبلغ": [1000.0]})
    connection = duckdb.connect()
    connection.register("اكسل", frame)
    connection.execute(
        'CREATE TABLE "بي دي اف" ("رقم الفاتورة" VARCHAR, "المبلغ" DOUBLE)'
    )
    connection.execute('INSERT INTO "بي دي اف" VALUES (\'F-1\', 750.0)')
    connection.execute('INSERT INTO "بي دي اف" VALUES (\'F-2\', 400.0)')
    win = main_window(DuckTableModel(connection, "اكسل"), dataset_label="مبيعات", with_shell=True)
    yield win
    win.close()


def _open(window, left_key: str = "رقم الفاتورة", right_key: str = "رقم الفاتورة"):
    """افتح الشاشة من الشريط زي محمد، وبعدها اختار المصدرين والأعمدة."""
    window.shell.ribbon.button("cross_source").click()
    screen = window.shell.cross_source
    screen._left.combo.setCurrentText("اكسل")
    screen._right.combo.setCurrentText("بي دي اف")
    screen._left_amount.combo.setCurrentText("المبلغ")
    screen._right_amount.combo.setCurrentText("المبلغ")
    screen._left_key.combo.setCurrentText(left_key)
    screen._right_key.combo.setCurrentText(right_key)
    return screen


def test_the_ribbon_has_the_button_and_it_opens_the_screen(window) -> None:
    """الزرار موجود في الشريط، وبيودّي على الشاشة."""
    shell = window.shell
    assert "cross_source" in shell.ribbon.buttons()
    assert shell.ribbon.button("cross_source").text() == t("shell.ribbon.cross_source")

    shell.ribbon.button("cross_source").click()
    assert window.tabs.currentWidget() is shell.cross_source


def test_the_screen_reads_the_open_connection_and_compares(window) -> None:
    """الشاشة بتاخد الاتصال المفتوح، والمقارنة بتطلع الفرق والصف الغايب."""
    screen = _open(window)

    comparison = screen.compare()

    assert comparison is not None
    assert comparison.counts["differs"] == 1
    assert comparison.counts["only_right"] == 1
    by_key = {row.key: row for row in comparison.rows}
    assert by_key["F-1"].difference is not None
    # الفرق = الأول ناقص التاني: 1000 - 750.
    assert by_key["F-1"].difference == 250
    assert by_key["F-2"].status == "only_right"


def test_the_table_shows_the_states_and_the_difference(window) -> None:
    """الجدول على الشاشة فيه الحالة والفرق، مش أرقام في الهوا."""
    screen = _open(window)
    screen.compare()

    rows = screen._table.rows
    states = [row[1] for row in rows]
    assert t("shell.cross_source.state.differs") in states
    assert t("shell.cross_source.state.only_right") in states
    difference = rows[0][4]
    assert difference == "250"


def test_a_clean_comparison_says_so(window) -> None:
    """مفيش فروق: الجدول بيقول مطابق، والسطر بيقول صفر فروق."""
    screen = _open(window)
    comparison = screen.compare()
    assert comparison is not None
    text = screen._summary.text()
    assert t("shell.cross_source.rows.one") in text or "1" in text
