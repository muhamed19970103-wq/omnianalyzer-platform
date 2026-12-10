"""The second family of assurance rules, each with a table it must and must not flag.

Every rule here gets the same treatment as the first seven: a ledger that holds
the problem, a ledger that does not, and an assertion that the difference is the
rule and nothing else.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import replace
from decimal import Decimal
from typing import Any

import duckdb
import pandas as pd
import pytest

from omni.assurance.engine import RULES, View, run_assurance
from omni.assurance.holidays import (
    GRADE_GAZETTE,
    GRADE_PRESIDENCY,
    coverage,
    grades,
    official_holidays,
    source_sha256_matches,
)

#: The day the future-date checks compare against, pinned so the suite never
#: depends on when it runs.
TODAY = dt.date(2026, 6, 1)

#: A ledger whose columns cover every rule in the engine.
LEDGER = View(
    name="src",
    row_column="row_id",
    entry_column="entry",
    debit_column="debit",
    credit_column="credit",
    amount_column="amount",
    account_column="account",
    document_column="document",
    document_date_column="document_date",
    posting_date_column="posting_date",
    sequence_column="serial",
    group_column="group_name",
    total_column="stated_total",
    detail_column="detail",
    approval_limit=Decimal("10000"),
)

#: One ledger row with nothing wrong with it.
CLEAN: dict[str, Any] = {
    "row_id": 1,
    "entry": "E1",
    "debit": 100.0,
    "credit": 100.0,
    "amount": 100.0,
    "account": "1100",
    "document": "DOC-1",
    "document_date": dt.date(2026, 3, 2),
    "posting_date": dt.date(2026, 3, 3),
    "serial": 1,
    "group_name": "G1",
    "stated_total": 100.0,
    "detail": 100.0,
}


def _run(
    rows: list[dict[str, Any]],
    *,
    rules: list[str] | None = None,
    view: View = LEDGER,
) -> list:
    connection = duckdb.connect()
    connection.register("frame", pd.DataFrame(rows))
    connection.execute("CREATE TABLE src AS SELECT * FROM frame")
    return run_assurance(connection, view, rules=rules, today=TODAY)


def _one(**changes: Any) -> list[dict[str, Any]]:
    row = dict(CLEAN)
    row.update(changes)
    return [row]


def _codes(findings: list) -> list[str]:
    return [finding.rule_id for finding in findings]


def _only(findings: list, rule_id: str) -> list:
    return [finding for finding in findings if finding.rule_id == rule_id]


def test_the_engine_carries_every_rule_in_the_registry() -> None:
    assert len(RULES) == 24
    assert {rule_id for rule_id, _ in RULES} >= {
        "SINGLE_SIDED_ENTRY",
        "LATE_POSTING",
        "FUTURE_DATE",
        "WEEKEND_POSTING",
        "ROUND_AMOUNT",
        "THRESHOLD_CLUSTERING",
        "EMPTY_ACCOUNT",
        "DUPLICATE_DOCUMENT",
        "ZERO_AMOUNT",
        "BENFORD_DEVIATION",
        "TOTAL_CONFLICT",
        "SEQUENCE_DUPLICATE",
        "OUT_OF_ORDER",
        "OFF_HOURS_POSTING",
        "RARE_ACCOUNT",
        "HOLIDAY_POSTING",
        "HOLIDAY_COVERAGE",
    }


def test_a_clean_ledger_still_produces_nothing_after_the_new_rules() -> None:
    rows = [
        dict(CLEAN),
        {
            **CLEAN,
            "row_id": 2,
            "entry": "E2",
            "document": "DOC-2",
            "serial": 2,
            "group_name": "G2",
            "posting_date": dt.date(2026, 3, 4),
        },
    ]
    assert _run(rows) == []


def test_an_entry_with_one_side_only_is_an_error() -> None:
    findings = _only(_run(_one(debit=0.0, credit=100.0)), "SINGLE_SIDED_ENTRY")

    assert len(findings) == 1
    assert findings[0].severity.value == "خطأ"
    assert findings[0].reference.key == "E1"
    assert "دائن فقط" in findings[0].detail_ar


def test_an_entry_with_both_sides_is_not_single_sided() -> None:
    assert "SINGLE_SIDED_ENTRY" not in _codes(_run(_one(debit=100.0, credit=100.0)))


def test_a_posting_more_than_a_month_after_its_document_is_late() -> None:
    findings = _only(
        _run(_one(document_date=dt.date(2026, 1, 5), posting_date=dt.date(2026, 3, 20))),
        "LATE_POSTING",
    )

    assert len(findings) == 1
    assert findings[0].severity.value == "تحذير"
    assert findings[0].reference.row == 1


def test_a_posting_inside_the_window_is_not_late() -> None:
    assert "LATE_POSTING" not in _codes(
        _run(_one(document_date=dt.date(2026, 3, 1), posting_date=dt.date(2026, 3, 20)))
    )


def test_a_date_after_today_is_flagged_against_the_pinned_day() -> None:
    findings = _only(_run(_one(posting_date=dt.date(2026, 9, 1))), "FUTURE_DATE")

    assert len(findings) == 1
    assert findings[0].reference.column == "posting_date"
    assert "2026-06-01" in findings[0].detail_ar


def test_a_date_before_today_is_not_flagged_as_future() -> None:
    assert "FUTURE_DATE" not in _codes(_run(_one(posting_date=dt.date(2026, 3, 3))))


def test_a_posting_on_a_friday_is_a_note() -> None:
    # 2026-03-06 is a Friday.
    findings = _only(_run(_one(posting_date=dt.date(2026, 3, 6))), "WEEKEND_POSTING")

    assert len(findings) == 1
    assert findings[0].severity.value == "ملاحظة"
    assert "الجمعة" in findings[0].detail_ar


def test_a_posting_on_a_saturday_is_a_note() -> None:
    # 2026-03-07 is a Saturday.
    findings = _only(_run(_one(posting_date=dt.date(2026, 3, 7))), "WEEKEND_POSTING")

    assert len(findings) == 1
    assert "السبت" in findings[0].detail_ar


def test_a_posting_on_a_working_day_is_not_a_note() -> None:
    # 2026-03-03 is a Tuesday.
    assert "WEEKEND_POSTING" not in _codes(_run(_one(posting_date=dt.date(2026, 3, 3))))


def test_an_amount_that_is_an_exact_thousand_is_a_warning() -> None:
    findings = _only(_run(_one(amount=5000.0, debit=5000.0, credit=5000.0)), "ROUND_AMOUNT")

    assert len(findings) == 1
    assert findings[0].severity.value == "تحذير"
    assert findings[0].reference.amount == "5,000.00".replace(",", "")


def test_an_amount_with_fils_is_not_a_round_amount() -> None:
    assert "ROUND_AMOUNT" not in _codes(_run(_one(amount=5000.25, debit=5000.25, credit=5000.25)))


def test_an_amount_just_under_the_approval_limit_is_clustered() -> None:
    findings = _only(_run(_one(amount=9800.0, debit=9800.0, credit=9800.0)), "THRESHOLD_CLUSTERING")

    assert len(findings) == 1
    assert "9,500.00" in findings[0].detail_ar
    assert "10,000.00" in findings[0].detail_ar


def test_an_amount_well_under_the_approval_limit_is_not_clustered() -> None:
    assert "THRESHOLD_CLUSTERING" not in _codes(
        _run(_one(amount=2000.0, debit=2000.0, credit=2000.0))
    )


def test_a_movement_with_no_account_is_a_warning() -> None:
    findings = _only(_run(_one(account=None)), "EMPTY_ACCOUNT")

    assert len(findings) == 1
    assert findings[0].reference.column == "account"


def test_a_blank_account_is_treated_as_missing() -> None:
    findings = _only(_run(_one(account="   ")), "EMPTY_ACCOUNT")

    assert len(findings) == 1


def test_a_movement_with_an_account_is_not_flagged() -> None:
    assert "EMPTY_ACCOUNT" not in _codes(_run(_one(account="1100")))


def test_the_same_table_and_day_give_the_same_findings_twice() -> None:
    rows = _one(posting_date=dt.date(2026, 9, 1), amount=9800.0, debit=9800.0, credit=9800.0)

    first = [(finding.rule_id, finding.detail_ar) for finding in _run(rows)]
    second = [(finding.rule_id, finding.detail_ar) for finding in _run(rows)]

    assert first == second


def test_every_new_rule_is_written_in_arabic() -> None:
    rows = [
        {
            **CLEAN,
            "row_id": 1,
            "entry": "E1",
            "debit": 0.0,
            "credit": 100.0,
            "account": None,
            "document_date": dt.date(2026, 1, 5),
            "posting_date": dt.date(2026, 9, 4),
            "amount": 5000.0,
        }
    ]
    findings = _run(rows)
    new_rules = {
        "SINGLE_SIDED_ENTRY",
        "LATE_POSTING",
        "FUTURE_DATE",
        "WEEKEND_POSTING",
        "ROUND_AMOUNT",
        "EMPTY_ACCOUNT",
        "DUPLICATE_DOCUMENT",
        "ZERO_AMOUNT",
        "BENFORD_DEVIATION",
    }

    assert {finding.rule_id for finding in findings} & new_rules
    for finding in findings:
        assert not any("a" <= character.lower() <= "z" for character in finding.title_ar)


def test_one_document_number_with_two_amounts_is_an_error() -> None:
    rows = [
        dict(CLEAN),
        {
            **CLEAN,
            "row_id": 2,
            "entry": "E2",
            "document": "DOC-1",
            "amount": 250.0,
            "debit": 250.0,
            "credit": 250.0,
            "serial": 2,
            "group_name": "G2",
            "document_date": dt.date(2026, 3, 5),
            "posting_date": dt.date(2026, 3, 5),
        },
    ]
    findings = _only(_run(rows), "DUPLICATE_DOCUMENT")

    assert len(findings) == 1
    assert findings[0].severity.value == "خطأ"
    assert findings[0].reference.key == "DOC-1"


def test_one_document_number_with_one_amount_is_not_flagged() -> None:
    rows = [
        dict(CLEAN),
        {
            **CLEAN,
            "row_id": 2,
            "entry": "E2",
            "document": "DOC-2",
            "serial": 2,
            "group_name": "G2",
            "posting_date": dt.date(2026, 3, 4),
        },
    ]
    assert "DUPLICATE_DOCUMENT" not in _codes(_run(rows))


def test_a_zero_amount_movement_is_a_note() -> None:
    findings = _only(_run(_one(amount=0.0)), "ZERO_AMOUNT")

    assert len(findings) == 1
    assert findings[0].severity.value == "ملاحظة"


def test_a_movement_that_moves_money_is_not_a_zero_note() -> None:
    assert "ZERO_AMOUNT" not in _codes(_run(_one(amount=100.0)))


def _first_digit_counts() -> list[float]:
    """A thousand amounts whose first digits follow Benford's proportions."""
    counts = {1: 301, 2: 176, 3: 125, 4: 97, 5: 79, 6: 67, 7: 58, 8: 51, 9: 46}
    return [float(digit) for digit, count in counts.items() for _ in range(count)]


def test_amounts_whose_first_digits_follow_benford_are_not_flagged() -> None:
    rows = [
        {
            **CLEAN,
            "row_id": index,
            "amount": amount,
            "debit": amount,
            "credit": amount,
            "document": f"DOC-{index}",
            "serial": index,
            "group_name": f"G{index}",
        }
        for index, amount in enumerate(_first_digit_counts(), start=1)
    ]
    assert "BENFORD_DEVIATION" not in _codes(_run(rows))


def test_amounts_that_all_start_with_nine_are_flagged_as_a_note() -> None:
    # A ledger where every amount starts with 9 is not money, it is a formula.
    # The amounts span three decades: a digit test on one narrow band of numbers is
    # refused as unusable rather than reported, so a narrow band would prove nothing.
    amounts = [
        9 * 10**decade + step * 10**decade / 100 for decade in range(4) for step in range(100)
    ]
    rows = [
        {
            **CLEAN,
            "row_id": index,
            "amount": amount,
            "debit": amount,
            "credit": amount,
            "document": f"DOC-{index}",
            "serial": index,
            "group_name": f"G{index}",
        }
        for index, amount in enumerate(amounts, start=1)
    ]
    findings = _only(_run(rows), "BENFORD_DEVIATION")

    assert len(findings) == 1
    assert findings[0].severity.value == "ملاحظة"
    assert "مؤشر للبحث مش دليل" in findings[0].detail_ar


def test_numbers_missing_before_the_lowest_document_are_a_gap() -> None:
    """A series that starts at 5 still misses 1 to 4: the gap is before the lowest number."""
    rows = [
        {**CLEAN, "row_id": index, "serial": serial} for index, serial in enumerate([5, 6, 7], 1)
    ]

    findings = _only(_run(rows), "SEQUENCE_GAP")

    assert len(findings) == 1
    assert "1, 2, 3, 4" in findings[0].detail_ar


def test_a_series_that_declares_its_start_is_not_missing_the_numbers_before_it() -> None:
    """A series documented as starting at 5 is complete, not missing four documents."""
    rows = [
        {**CLEAN, "row_id": index, "serial": serial} for index, serial in enumerate([5, 6, 7], 1)
    ]

    assert "SEQUENCE_GAP" not in _codes(_run(rows, view=replace(LEDGER, sequence_start=5)))


def test_a_series_that_declares_its_start_still_reports_a_gap_inside_it() -> None:
    rows = [{**CLEAN, "row_id": index, "serial": serial} for index, serial in enumerate([5, 7], 1)]

    findings = _only(_run(rows, view=replace(LEDGER, sequence_start=5)), "SEQUENCE_GAP")

    assert len(findings) == 1
    assert "6" in findings[0].detail_ar


def test_a_series_that_starts_at_one_has_nothing_missing_before_it() -> None:
    rows = [
        {**CLEAN, "row_id": index, "serial": serial} for index, serial in enumerate([1, 2, 3], 1)
    ]

    assert "SEQUENCE_GAP" not in _codes(_run(rows))


def test_a_negative_start_is_refused() -> None:
    rows = [{**CLEAN, "row_id": 1, "serial": 1}]

    with pytest.raises(ValueError, match="sequence_start"):
        _run(rows, view=replace(LEDGER, sequence_start=-1))


def _numbered(serials: list[int]) -> list[dict[str, Any]]:
    return [
        {**CLEAN, "row_id": index, "serial": serial, "document": f"DOC-{index}"}
        for index, serial in enumerate(serials, 1)
    ]


def test_a_repeated_document_number_is_reported_with_how_often_it_appears() -> None:
    findings = _only(_run(_numbered([1, 2, 2, 3])), "SEQUENCE_DUPLICATE")

    assert len(findings) == 1
    assert "مستخدم 2 مرات" in findings[0].detail_ar
    assert findings[0].reference.key == "2"


def test_distinct_document_numbers_are_not_duplicates() -> None:
    assert "SEQUENCE_DUPLICATE" not in _codes(_run(_numbered([1, 2, 3])))


def test_a_number_that_arrives_after_a_higher_one_is_out_of_order() -> None:
    findings = _only(_run(_numbered([1, 3, 2])), "OUT_OF_ORDER")

    assert len(findings) == 1
    assert "الرقم 2" in findings[0].detail_ar
    assert "بعد 3" in findings[0].detail_ar


def test_numbers_that_climb_are_in_order() -> None:
    assert "OUT_OF_ORDER" not in _codes(_run(_numbered([1, 2, 3])))


def _posted(times: list[str]) -> list[dict[str, Any]]:
    return [
        {**CLEAN, "row_id": index, "serial": index, "document": f"DOC-{index}", "at": at}
        for index, at in enumerate(times, 1)
    ]


POSTED = replace(LEDGER, posting_time_column="at")


def test_a_posting_after_hours_is_a_note() -> None:
    rows = _posted(["09:15:00", "22:40:00"])

    findings = _only(_run(rows, view=POSTED), "OFF_HOURS_POSTING")

    assert len(findings) == 1
    assert "22:40:00" in findings[0].detail_ar


def test_a_posting_inside_work_hours_is_not_flagged() -> None:
    rows = _posted(["09:15:00", "17:00:00"])

    assert "OFF_HOURS_POSTING" not in _codes(_run(rows, view=POSTED))


def test_the_workday_window_is_a_declared_parameter() -> None:
    rows = _posted(["06:00:00"])
    night_shift = replace(POSTED, workday_start=0, workday_end=24)

    assert "OFF_HOURS_POSTING" not in _codes(_run(rows, view=night_shift))


def _accounts(names: list[str]) -> list[dict[str, Any]]:
    return [
        {**CLEAN, "row_id": index, "serial": index, "document": f"DOC-{index}", "account": name}
        for index, name in enumerate(names, 1)
    ]


def test_an_account_used_once_is_rare() -> None:
    findings = _only(_run(_accounts(["1100", "1100", "1100", "9999"])), "RARE_ACCOUNT")

    assert len(findings) == 1
    assert "9999" in findings[0].detail_ar


def test_an_account_used_often_is_not_rare() -> None:
    assert "RARE_ACCOUNT" not in _codes(_run(_accounts(["1100", "1100", "1100"])))


def _posted_on(days: list[dt.date]) -> list[dict[str, Any]]:
    return [
        {
            **CLEAN,
            "row_id": index,
            "serial": index,
            "document": f"DOC-{index}",
            "posting_date": day,
        }
        for index, day in enumerate(days, 1)
    ]


def test_a_posting_on_an_official_holiday_is_named_as_such() -> None:
    """7 January 2026 is عيد الميلاد المجيد in the stored presidency.eg list."""
    findings = _only(_run(_posted_on([dt.date(2026, 1, 7)])), "HOLIDAY_POSTING")

    assert len(findings) == 1
    assert "عيد الميلاد المجيد" in findings[0].detail_ar
    assert "2026-01-07" in findings[0].detail_ar
    assert "قرار في الجريدة الرسمية" in findings[0].detail_ar
    assert "رقم 33 لسنة 2026" in findings[0].detail_ar


def test_a_plain_working_day_is_neither_weekend_nor_holiday() -> None:
    codes = _codes(_run(_posted_on([dt.date(2026, 1, 6)])))

    assert "WEEKEND_POSTING" not in codes
    assert "HOLIDAY_POSTING" not in codes


def test_a_friday_posting_is_a_weekend_and_not_a_holiday() -> None:
    """2026-01-09 is a Friday and not in the stored holiday list."""
    codes = _codes(_run(_posted_on([dt.date(2026, 1, 9)])))

    assert "WEEKEND_POSTING" in codes
    assert "HOLIDAY_POSTING" not in codes


def test_a_holiday_that_falls_on_the_weekend_is_reported_once_as_a_holiday() -> None:
    """2026-04-25 (تحرير سيناء) is a Saturday, so both rules could fire: only the holiday does."""
    codes = _codes(_run(_posted_on([dt.date(2026, 4, 25)])))

    assert "HOLIDAY_POSTING" in codes
    assert "WEEKEND_POSTING" not in codes


def test_a_year_without_a_stored_holiday_list_says_so() -> None:
    findings = _only(_run(_posted_on([dt.date(2027, 3, 2)])), "HOLIDAY_COVERAGE")

    assert len(findings) == 1
    assert "غير مغطاة" in findings[0].detail_ar
    assert "2027" in findings[0].detail_ar


def test_a_covered_year_is_not_reported_as_uncovered() -> None:
    assert "HOLIDAY_COVERAGE" not in _codes(_run(_posted_on([dt.date(2026, 3, 3)])))


def test_a_day_with_only_the_presidency_page_says_it_is_a_lower_grade() -> None:
    """13 April 2026 (شم النسيم) has no gazette decision stored: the finding says so."""
    findings = _only(_run(_posted_on([dt.date(2026, 4, 13)])), "HOLIDAY_POSTING")

    assert len(findings) == 1
    assert "أدنى درجة" in findings[0].detail_ar
    assert "presidency.eg" in findings[0].detail_ar


def test_the_two_grades_are_counted_separately() -> None:
    counted = grades(2026)

    assert counted[GRADE_GAZETTE] == 2
    assert counted[GRADE_PRESIDENCY] == 19
    assert "مغطاة جزئيًا" in coverage(2026)


def test_the_stored_holiday_page_still_hashes_to_its_recorded_digest() -> None:
    assert source_sha256_matches(2026) is True
    assert "مفيش أي قرار معروف" in coverage(2027)
    assert len(official_holidays(2026)) == 21


def test_a_known_decision_with_no_stored_copy_is_not_called_uncovered() -> None:
    """2024's decision 1922 is documented; its printed copy is not here, and it says which."""
    text = coverage(2024)

    assert "لم يُعثر على نسخة مخزّنة" in text
    assert "1922" in text
    assert "مفيش أي قرار معروف" not in text


def test_a_year_with_a_partly_stored_decision_says_how_much_is_stored() -> None:
    text = coverage(2025)

    assert "294" in text
    assert "مخزّن" in text
    assert "لم يُعثر على نسخة مخزّنة" in text


def test_a_year_with_no_known_decision_at_all_says_that_instead() -> None:
    assert "مفيش أي قرار معروف" in coverage(2019)


def test_an_uncovered_year_in_the_ledger_names_what_is_known() -> None:
    findings = _only(_run(_posted_on([dt.date(2024, 6, 17)])), "HOLIDAY_COVERAGE")

    assert len(findings) == 1
    assert "1922" in findings[0].detail_ar
    assert "لم يُعثر على نسخة مخزّنة" in findings[0].detail_ar


def test_the_stored_2025_decree_still_hashes_to_its_recorded_digest() -> None:
    assert source_sha256_matches(2025) is True
