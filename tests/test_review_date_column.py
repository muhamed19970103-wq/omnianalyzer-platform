"""فحص «خارج الفترة» بيلاقي عمود التاريخ من قيمه، مش من اسمه.

العيب اللي الاختبار ده بيثبته: `review.py` كان بيدوّر على عمود التاريخ
بالاسم من قائمة (`date`, `التاريخ`, ...). ملف فيه «تاريخ الفاتورة» — أشهر
اسم في شغل مكتب محاسبة — كان بيعدّي من غير فحص، والشاشة تفضل ساكتة كأن
مفيش حاجة غلط.
"""

from __future__ import annotations

import os
from datetime import date

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture(scope="module")
def app():
    from omni.ui.app import create_app

    return create_app([])


def _model(columns: dict[str, list[object]]):
    import duckdb
    import pandas as pd

    from omni.ui.grid import DuckTableModel

    connection = duckdb.connect()
    connection.register("src", pd.DataFrame(columns))
    return DuckTableModel(connection, "src")


@pytest.mark.usefixtures("app")
def test_a_row_outside_the_period_is_caught_under_an_unusual_date_column_name() -> None:
    from omni.ui.review import OUT_OF_PERIOD, review_queue

    model = _model(
        {
            "تاريخ الفاتورة": ["2026-01-10", "2026-01-20", "2026-09-30"],
            "المبلغ": [100.0, 200.0, 300.0],
        }
    )
    items = review_queue(model, period=(date(2026, 1, 1), date(2026, 1, 31)))
    assert [item.code for item in items] == [OUT_OF_PERIOD]
    assert items[0].row == 2


@pytest.mark.usefixtures("app")
def test_a_named_date_column_still_wins_as_the_hint() -> None:
    from omni.ui.review import OUT_OF_PERIOD, review_queue

    model = _model(
        {
            "التاريخ": ["2026-02-10"],
            "تاريخ الفاتورة": ["2026-01-10"],
            "المبلغ": [50.0],
        }
    )
    items = review_queue(model, period=(date(2026, 1, 1), date(2026, 1, 31)))
    assert [item.code for item in items] == [OUT_OF_PERIOD]
    # العمود المسمّى «التاريخ» هو المرجع، والتاريخ اللي فيه (فبراير) بره الفترة.
    assert items[0].column == "التاريخ"


@pytest.mark.usefixtures("app")
def test_a_table_with_no_dates_raises_no_period_finding() -> None:
    from omni.ui.review import review_queue

    model = _model({"البند": ["توريد", "خدمات"], "المبلغ": [10.0, 20.0]})
    assert [
        item.code for item in review_queue(model, period=(date(2026, 1, 1), date(2026, 1, 31)))
    ] == []
