"""العينة: زرار في شاشة الفحص بيسحب صفوف من الجدول المفتوح، وبالبذرة تتعاد.

`omni.assurance.sampling` كان موجود في الحزمة ومفيش زرار بينده عليه، فالمستخدم
ما كانش يقدر يوصل له. الاختبار ده بيدوس الزرار (ضغطة ماوس حقيقية) ويتأكد إن
الصفوف اللي ظهرت جاية من المحرك، وإن السطر بيكتب الطريقة والبذرة والبصمة، وإن
نفس البذرة بتسحب نفس الصفوف تاني.
"""

from __future__ import annotations

import os

import duckdb
import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from omni.ui.app import create_app
from omni.ui.components.buttons import Button
from omni.ui.shell.assurance_screen import AssuranceScreen


@pytest.fixture(scope="module", autouse=True)
def app():
    """تطبيق واحد للملف كله."""
    return create_app([])


@pytest.fixture
def source():
    """جدول فيه ٢٠٠ مستند برقم ومبلغ، زي سلسلة مستندات حقيقية."""
    connection = duckdb.connect()
    connection.execute(
        "CREATE TABLE vouchers AS SELECT "
        """'INV-' || lpad(CAST(i AS VARCHAR), 6, '0') AS "رقم المستند", """
        'i * 10 AS "المبلغ" '
        "FROM range(1, 201) AS t(i)"
    )
    return connection, "vouchers"


def _screen(theme: str = "light") -> AssuranceScreen:
    return AssuranceScreen(theme)


def _press(screen: AssuranceScreen) -> Button:
    """دوس الزرار زي المستخدم: ضغطة ماوس على الزرار اللي على الشاشة."""
    button = screen.findChild(Button, "AssuranceSample")
    assert button is not None, "مفيش زرار عينة على شاشة الفحص"
    QTest.mouseClick(button, Qt.MouseButton.LeftButton)
    return button


def test_the_sample_button_is_offered_only_after_a_table_is_open(source) -> None:
    screen = _screen()
    button = screen.findChild(Button, "AssuranceSample")
    assert button is not None
    assert not button.isEnabled(), "الزرار شغال من غير جدول مفتوح"

    connection, name = source
    screen.set_source(connection, name)

    assert button.isEnabled(), "الزرار فضل مقفول بعد ما الجدول اتفتح"


def test_pressing_the_button_draws_a_sample_of_the_open_table(source) -> None:
    connection, name = source
    screen = _screen()
    screen.set_source(connection, name)

    _press(screen)

    indexes = screen.sample_indexes()
    assert len(indexes) == screen.SAMPLE_SIZE
    assert list(indexes) == sorted(set(indexes)), "العينة فيها تكرار أو مش مرتبة"
    assert all(0 <= index < 200 for index in indexes)
    assert screen._sample_table.row_count == screen.SAMPLE_SIZE
    assert not screen._sample_table.isHidden(), "الجدول اللي فيه العينة فضل مخفي"
    assert str(screen.SAMPLE_SEED) in screen.sample_summary()
    assert "عينة" in screen.sample_summary()


def test_the_same_seed_draws_the_same_rows_twice(source) -> None:
    """العينة اللي مش بتتعاد مش دليل: نفس البذرة لازم تسحب نفس الصفوف."""
    connection, name = source
    first = _screen()
    first.set_source(connection, name)
    _press(first)

    second = _screen()
    second.set_source(connection, name)
    _press(second)

    assert first.sample_indexes() == second.sample_indexes()
    assert first.sample_summary() == second.sample_summary()


def test_a_small_table_is_sampled_whole() -> None:
    connection = duckdb.connect()
    connection.execute('CREATE TABLE few AS SELECT i AS "رقم" FROM range(1, 8) AS t(i)')
    screen = _screen()
    screen.set_source(connection, "few")

    _press(screen)

    assert screen.sample_indexes() == (0, 1, 2, 3, 4, 5, 6)
    assert screen._sample_table.row_count == 7


def test_an_empty_table_says_so_instead_of_drawing_nothing() -> None:
    connection = duckdb.connect()
    connection.execute('CREATE TABLE none_at_all AS SELECT 1 AS "رقم" WHERE 1 = 0')
    screen = _screen()
    screen.set_source(connection, "none_at_all")

    _press(screen)

    assert screen.sample_indexes() == ()
    assert screen._sample_table.isHidden(), "جدول العينة ظهر على جدول فاضي"
    assert "فاضي" in screen.sample_summary()
