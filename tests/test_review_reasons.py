"""أسباب المراجعة الخمسة: كل سبب بيثبت من البيانات، ومفيش سبب بيتخمّن.

الاختبارات دي بتشتغل على جداول حقيقية عبر `DuckTableModel`، لأن العيب اللي كان
موجود مش في الحساب بس: الطابور كان بيعرض «خلايا فاضية» وخلاص، فمحاسب بيفتح
«المراجعة» على دفتر فيه ٣١ قيد مش مرحّل وكان بيشوف صفر بند.
"""

from __future__ import annotations

import os
from datetime import date

import duckdb
import pandas as pd
import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from omni.ui.app import create_app
from omni.ui.grid import DuckTableModel
from omni.ui.review import (
    DUPLICATE,
    MISSING_CODE,
    OUT_OF_PERIOD,
    OUTLIER,
    UNPOSTED,
    outlier_rules,
    review_queue,
)


@pytest.fixture(scope="module", autouse=True)
def app():
    """تطبيق واحد للملف كله."""
    return create_app([])


def model(frame: pd.DataFrame, name: str = "src") -> DuckTableModel:
    """موديل شبكة على إطار حقيقي."""
    connection = duckdb.connect()
    connection.register(name, frame)
    return DuckTableModel(connection, name)


def ledger() -> pd.DataFrame:
    """دفتر فيه الأسباب الخمسة، كل واحد في صف معروف."""
    return pd.DataFrame(
        {
            "التاريخ": ["2026-01-05", "2026-01-06", "2026-01-07", "2026-01-08", "2026-03-01"],
            "الحساب": ["100", "101", "102", "103", "104"],
            "المبلغ": [100.0, 110.0, 105.0, 900.0, 100.0],
            "الحالة": ["مرحّل", "مسودة", "مرحّل", "مرحّل", "مسودة"],
            "البيان": ["إيراد", "", "مصروف", "إيراد", "إيراد"],
        }
    )


def codes(items) -> set[str]:
    return {item.code for item in items}


def test_a_ledger_with_a_status_column_reports_the_unposted_entries() -> None:
    items = review_queue(model(ledger()))

    assert UNPOSTED in codes(items), "القيود المسودة ما اتلقطتش"
    unposted_rows = {item.row for item in items if item.code == UNPOSTED}
    assert unposted_rows == {1, 4}, unposted_rows


def test_a_ledger_without_a_status_column_never_invents_unposted() -> None:
    frame = ledger().drop(columns=["الحالة"])

    items = review_queue(model(frame))

    assert UNPOSTED not in codes(items), "اخترعنا «غير مرحّل» من غير عمود حالة"


def test_an_empty_cell_is_reported_with_its_column() -> None:
    items = review_queue(model(ledger()))

    missing = [item for item in items if item.code == MISSING_CODE]
    assert missing, "الخلية الفاضية ما اتلقطتش"
    assert missing[0].column == "البيان"


def test_a_date_outside_the_period_is_reported_only_when_a_period_is_given() -> None:
    table = model(ledger())

    assert OUT_OF_PERIOD not in codes(review_queue(table)), "بند اتقال من غير فترة"
    items = review_queue(table, period=(date(2026, 1, 1), date(2026, 1, 31)))
    outside = [item for item in items if item.code == OUT_OF_PERIOD]
    assert outside, "مفيش بند خارج الفترة"
    assert outside[0].row == 4, outside


def test_the_unusual_amount_rule_is_visible_with_its_mean_and_limit() -> None:
    table = model(ledger())

    rules = outlier_rules(table, multiple=2.0)
    assert rules, "مفيش عمود مبلغ اتحسب له حد"
    rule = rules[0]
    assert rule.multiple == 2.0
    assert rule.limit == pytest.approx(rule.mean * 2.0)
    items = review_queue(table, multiple=2.0)
    outliers = [item for item in items if item.code == OUTLIER]
    assert outliers, "مفيش بند مبلغ شاذ"
    assert outliers[0].row == 3, outliers
    assert f"{rule.limit:,.2f}" in outliers[0].why, outliers[0].why


def test_two_identical_entries_are_reported_as_a_possible_duplicate() -> None:
    frame = pd.DataFrame(
        {
            "التاريخ": ["2026-01-05", "2026-01-05", "2026-02-05"],
            "الحساب": ["100", "100", "101"],
            "المبلغ": [100.0, 100.0, 130.0],
        }
    )

    items = review_queue(model(frame))

    duplicates = [item for item in items if item.code == DUPLICATE]
    assert duplicates, "التكرار ما اتلقطش"
    assert duplicates[0].row == 1, duplicates
