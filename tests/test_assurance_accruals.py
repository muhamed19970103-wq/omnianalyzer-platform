"""Accrual checks: nothing expensed without cover, nothing accrued without a reversal."""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

import pyarrow as pa
import pytest

from omni.assurance.accruals import (
    Accrual,
    Expense,
    accruals_from_table,
    check_accruals,
    expenses_from_table,
    next_period,
)
from omni.core.exceptions import OmniError


def expense(**overrides: object) -> Expense:
    values: dict[str, object] = {
        "reference": "E-1",
        "account": "6100",
        "period": "2026-01",
        "amount": Decimal("500"),
    }
    values.update(overrides)
    return Expense(**values)  # type: ignore[arg-type]


def accrual(**overrides: object) -> Accrual:
    values: dict[str, object] = {
        "reference": "AC-1",
        "account": "6100",
        "period": "2026-01",
        "amount": Decimal("500"),
    }
    values.update(overrides)
    return Accrual(**values)  # type: ignore[arg-type]


def test_next_period_rolls_the_year() -> None:
    assert next_period("2026-01") == "2026-02"
    assert next_period("2026-12") == "2027-01"


def test_a_period_that_is_not_a_month_is_refused() -> None:
    with pytest.raises(OmniError) as raised:
        next_period("2026-13")

    assert raised.value.code == "OMNI-ASS-012"


def test_an_expense_with_an_invoice_needs_no_accrual() -> None:
    report = check_accruals([expense(invoice_reference="INV-9")], [])

    assert report.clean
    assert report.expenses_checked == 1


def test_an_expense_without_an_invoice_and_without_an_accrual_is_reported() -> None:
    report = check_accruals([expense(amount=Decimal("750.25"))], [])

    [finding] = report.findings
    assert finding.rule_id == "ACCRUAL_MISSING"
    assert finding.severity == "خطأ"
    assert finding.difference == Decimal("750.25")
    assert report.missing_total == Decimal("750.25")


def test_an_expense_covered_by_an_accrual_is_not_reported() -> None:
    report = check_accruals([expense()], [accrual(reversed_in="2026-02")])

    assert report.clean


def test_an_accrual_that_was_not_reversed_is_reported() -> None:
    report = check_accruals([], [accrual(amount=Decimal("1200"))])

    [finding] = report.findings
    assert finding.rule_id == "ACCRUAL_NOT_REVERSED"
    assert finding.expected == Decimal("1200.00")
    assert report.unreversed_total == Decimal("1200.00")


def test_a_reversal_of_a_different_amount_is_reported() -> None:
    report = check_accruals(
        [],
        [accrual(amount=Decimal("500"), reversed_in="2026-02", reversed_amount=Decimal("480"))],
    )

    [finding] = report.findings
    assert finding.rule_id == "ACCRUAL_REVERSAL_MISMATCH"
    assert finding.difference == Decimal("-20.00")
    assert report.mismatch_total == Decimal("20.00")


def test_a_reversal_inside_the_tolerance_is_not_reported() -> None:
    report = check_accruals(
        [],
        [accrual(amount=Decimal("500"), reversed_in="2026-02", reversed_amount=Decimal("500.01"))],
    )

    assert report.clean


def test_the_account_and_period_must_both_match_for_cover() -> None:
    covered_elsewhere = check_accruals([expense(account="6200")], [accrual(reversed_in="2026-02")])
    next_month_only = check_accruals([expense(period="2026-02")], [accrual(reversed_in="2026-02")])

    assert [finding.rule_id for finding in covered_elsewhere.findings] == ["ACCRUAL_MISSING"]
    assert [finding.rule_id for finding in next_month_only.findings] == ["ACCRUAL_MISSING"]


def test_the_report_serialises_with_the_piastres_intact() -> None:
    report = check_accruals([expense(amount=Decimal("750.25"))], [])

    payload = json.loads(json.dumps(report.to_dict()))

    assert payload["missing_total"] == "750.25"
    assert payload["clean"] is False
    assert payload["findings"][0]["difference"] == "750.25"


def test_a_smaller_accrual_does_not_cover_a_larger_expense() -> None:
    report = check_accruals(
        [expense(amount=Decimal("900"))], [accrual(amount=Decimal("100"), reversed_in="2026-02")]
    )

    assert [finding.rule_id for finding in report.findings] == ["ACCRUAL_MISSING"]


def test_one_accrual_covers_one_expense_only() -> None:
    report = check_accruals(
        [expense(reference="E-1"), expense(reference="E-2")],
        [accrual(reversed_in="2026-02")],
    )

    assert [finding.reference for finding in report.findings] == ["E-2"]


def test_an_accrual_that_names_the_expense_covers_it() -> None:
    report = check_accruals(
        [expense(reference="E-9", amount=Decimal("900"))],
        [
            accrual(
                amount=Decimal("100"), covers=("E-9",), reversed_in="2026-02", reversed_amount=None
            )
        ],
    )

    assert report.clean


def test_an_expense_list_without_an_amount_column_is_refused_by_code() -> None:
    """A file missing a column fails with its own code, not with a KeyError.

    The reader is what the screen calls first, so this is the path a user meets
    when they pick the wrong file: it has to say which column is missing.
    """
    table = pa.table({"reference": ["E-1"], "account": ["6100"], "period": ["2026-01"]})

    with pytest.raises(OmniError) as raised:
        expenses_from_table(table)

    assert raised.value.code == "OMNI-ASS-013"
    assert raised.value.context["missing"] == ["amount"]


def test_an_accrual_register_without_a_period_column_is_refused_by_code() -> None:
    """The accrual register refuses a missing column with its own code."""
    table = pa.table({"reference": ["AC-1"], "account": ["6100"], "amount": [100]})

    with pytest.raises(OmniError) as raised:
        accruals_from_table(table)

    assert raised.value.code == "OMNI-ASS-014"
    assert raised.value.context["missing"] == ["period"]


def test_a_covers_cell_is_split_on_whatever_separator_the_file_uses() -> None:
    from omni.assurance.accruals import parse_covers  # noqa: PLC0415 - the rule under test

    assert parse_covers("E-1,E-2") == ("E-1", "E-2")
    assert parse_covers("E-1; E-2 |E-3") == ("E-1", "E-2", "E-3")
    assert parse_covers("E-1، E-2") == ("E-1", "E-2")
    assert parse_covers("  ") == ()
    assert parse_covers(None) == ()


def test_a_small_accrual_covers_a_larger_expense_when_the_file_says_so(tmp_path: Path) -> None:
    import openpyxl  # noqa: PLC0415 - only this test writes a workbook

    from omni.assurance.accruals import accruals_from_table  # noqa: PLC0415
    from omni.ingest import ingest  # noqa: PLC0415

    workbook = openpyxl.Workbook()
    sheet = workbook.active
    sheet.title = "accruals"
    sheet.append(["reference", "account", "period", "amount", "reversed_in", "covers"])
    sheet.append(["AC-1", "6100", "2026-01", 100, "2026-02", "E-1, E-2"])
    path = tmp_path / "accruals.xlsx"
    workbook.save(path)

    [read] = accruals_from_table(ingest(path).tables[0].table)

    assert read.covers == ("E-1", "E-2")
    report = check_accruals([expense(reference="E-2", amount=Decimal("900"))], [read])
    assert report.clean


def test_one_accrual_naming_two_expenses_covers_both() -> None:
    """A covers cell that names two expenses covers both of them.

    Measured 2026-12-11 on the first version of this rule: the accrual was taken out of
    the pool when it covered the first expense, so the second one was reported as
    ``ACCRUAL_MISSING`` although the file named it. A false finding on a money check is
    worse than no check: the accountant is sent to look for an accrual that is there.
    """
    held = accrual(amount=Decimal("100"), covers=("E-1", "E-2"), reversed_in="2026-02")
    report = check_accruals(
        [
            expense(reference="E-1", amount=Decimal("900")),
            expense(reference="E-2", amount=Decimal("900")),
        ],
        [held],
    )

    assert report.clean, [(finding.reference, finding.rule_id) for finding in report.findings]
