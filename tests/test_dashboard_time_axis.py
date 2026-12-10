"""محور «حسب التاريخ» بيتقرا بالزمن، والمحور غير الزمني بيفضل بالترتيب بالقيمة.

العيب اللي الاختبارات دي بتحرسه: عمود تاريخ بيوصل كنص (زي ما CSV وExcel
بيوصلوا)، فالشاشة كانت بتعدّه فئة وترتّبه بالمبلغ — رسم عنوانه «حسب التاريخ»
ومحوره مش بترتيب الزمن بيقول للقارئ إن الاتجاه تصاعدي وهو مش كده.
"""

from __future__ import annotations

import os

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture(scope="module")
def app():
    from omni.ui.app import create_app

    return create_app([])


def _screen(columns: dict[str, list[object]]):
    import duckdb
    import pandas as pd

    from omni.ui.grid import DuckTableModel
    from omni.ui.shell.dashboard import DashboardScreen

    connection = duckdb.connect()
    connection.register("src", pd.DataFrame(columns))
    return DashboardScreen(DuckTableModel(connection, "src"), "light")


@pytest.mark.usefixtures("app")
def test_a_date_column_that_arrived_as_text_still_reads_in_time_order() -> None:
    """عمود تاريخ نصي بترتيب عشوائي → المحور مرتب تصاعدي، مش بالمبلغ."""
    screen = _screen(
        {
            "التاريخ": ["2026-03-08", "2026-01-05", "2026-02-19", "2026-01-12"],
            "المبلغ": [6400.75, 12500.0, 2100.0, 4300.5],
        }
    )
    screen._on_dimension("التاريخ")
    screen._on_measure("المبلغ")
    labels = [label for label, _value in screen.series()]
    assert labels == ["2026-01-05", "2026-01-12", "2026-02-19", "2026-03-08"]


@pytest.mark.usefixtures("app")
def test_a_date_column_with_a_time_part_is_read_in_time_order_too() -> None:
    screen = _screen(
        {
            "الوقت": ["2026-02-01T09:30", "2026-01-01T22:15", "2026-01-15T08:00"],
            "المبلغ": [100.0, 300.0, 200.0],
        }
    )
    screen._on_dimension("الوقت")
    screen._on_measure("المبلغ")
    assert [label for label, _value in screen.series()] == [
        "2026-01-01T22:15",
        "2026-01-15T08:00",
        "2026-02-01T09:30",
    ]


@pytest.mark.usefixtures("app")
def test_a_category_column_keeps_the_value_order() -> None:
    """عمود مش زمني: الأكبر الأول، زي ما القارئ متوقعه للمقارنة."""
    screen = _screen(
        {
            "البند": ["كهرباء", "إيجار", "رواتب"],
            "المبلغ": [410.0, 1200.0, 3400.0],
        }
    )
    screen._on_dimension("البند")
    screen._on_measure("المبلغ")
    assert [label for label, _value in screen.series()] == ["رواتب", "إيجار", "كهرباء"]
