"""The assurance checks the screen calls: one rule, one flagged row, one clean run.

Each rule gets two tables: one that contains the problem and one that does not.
A rule that fires on both is not a check, it is noise, and the clean table is
what proves the difference.
"""

from __future__ import annotations

import re
from datetime import date
from typing import Any

import duckdb
import pandas as pd
import pytest

from omni.assurance.engine import (
    RULES,
    Finding,
    Reference,
    Severity,
    View,
    run_assurance,
    summarise,
)
from omni.core.exceptions import OmniValueError

#: A ledger with every column the rules read, all named the same in every test.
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
)

#: A row of that ledger with nothing wrong with it.
CLEAN: dict[str, Any] = {
    "row_id": 1,
    "entry": "E1",
    "debit": 100.0,
    "credit": 100.0,
    "amount": 100.0,
    "account": "1100",
    "document": "DOC-1",
    "document_date": date(2026, 3, 1),
    "posting_date": date(2026, 3, 2),
    "serial": 1,
    "group_name": "G1",
    "stated_total": 100.0,
    "detail": 100.0,
}


def _connect(rows: list[dict[str, Any]]) -> duckdb.DuckDBPyConnection:
    """An in-memory database holding ``rows`` as the view the checks read."""
    connection = duckdb.connect()
    connection.register("frame", pd.DataFrame(rows))
    connection.execute("CREATE TABLE src AS SELECT * FROM frame")
    return connection


def _row(**changes: Any) -> dict[str, Any]:
    """One ledger row, with only the named fields changed."""
    row = dict(CLEAN)
    row.update(changes)
    return row


def _codes(findings: list[Finding]) -> list[str]:
    return [finding.rule_id for finding in findings]


def _only(findings: list[Finding], rule_id: str) -> list[Finding]:
    return [finding for finding in findings if finding.rule_id == rule_id]


def test_a_clean_ledger_produces_no_findings() -> None:
    rows = [
        _row(row_id=1, entry="E1", serial=1, group_name="G1"),
        _row(row_id=2, entry="E2", serial=2, document="DOC-2", group_name="G2"),
    ]
    assert run_assurance(_connect(rows), LEDGER) == []


def test_an_unbalanced_entry_is_an_error_naming_the_difference() -> None:
    rows = [
        _row(row_id=1, entry="E1", debit=100.0, credit=90.0, amount=100.0),
        _row(row_id=2, entry="E2"),
    ]
    findings = _only(run_assurance(_connect(rows), LEDGER), "UNBALANCED_ENTRY")

    assert len(findings) == 1
    assert findings[0].severity is Severity.ERROR
    assert findings[0].title_ar == "قيد غير متوازن"
    assert findings[0].reference.key == "E1"
    # The difference is signed: debits exceed credits by ten.
    assert findings[0].reference.amount == "10.00"


def test_a_balanced_ledger_is_not_flagged_for_balance() -> None:
    rows = [_row(row_id=1, entry="E1", debit=250.0, credit=250.0, amount=250.0)]
    assert "UNBALANCED_ENTRY" not in _codes(run_assurance(_connect(rows), LEDGER))


def test_a_stated_total_that_is_not_the_sum_of_its_details_is_an_error() -> None:
    rows = [
        _row(row_id=1, group_name="G1", stated_total=1000.0, detail=400.0),
        _row(row_id=2, group_name="G1", stated_total=1000.0, detail=500.0),
    ]
    findings = _only(run_assurance(_connect(rows), LEDGER), "TOTAL_MISMATCH")

    assert len(findings) == 1
    assert findings[0].severity is Severity.ERROR
    assert findings[0].reference.key == "G1"
    # Details sum to 900 against a stated 1000, so the gap is a hundred.
    assert findings[0].reference.amount == "100.00"


def test_a_total_that_matches_its_details_is_not_flagged() -> None:
    rows = [
        _row(row_id=1, group_name="G1", stated_total=900.0, detail=400.0),
        _row(row_id=2, group_name="G1", stated_total=900.0, detail=500.0),
    ]
    assert "TOTAL_MISMATCH" not in _codes(run_assurance(_connect(rows), LEDGER))


def test_a_movement_without_a_document_is_an_error() -> None:
    rows = [_row(row_id=1, document=None, amount=500.0)]
    findings = _only(run_assurance(_connect(rows), LEDGER), "MISSING_DOCUMENT")

    assert len(findings) == 1
    assert findings[0].severity is Severity.ERROR
    assert findings[0].reference.column == "document"
    assert findings[0].reference.amount == "500.00"


def test_a_movement_with_a_document_is_not_flagged() -> None:
    rows = [_row(row_id=1, document="DOC-9", amount=500.0)]
    assert "MISSING_DOCUMENT" not in _codes(run_assurance(_connect(rows), LEDGER))


def test_a_posting_dated_before_its_document_is_a_warning() -> None:
    rows = [_row(row_id=7, document_date=date(2026, 3, 10), posting_date=date(2026, 3, 1))]
    findings = _only(run_assurance(_connect(rows), LEDGER), "REVERSED_DATE")

    assert len(findings) == 1
    assert findings[0].severity is Severity.WARNING
    assert findings[0].reference.row == 7


def test_a_posting_after_its_document_is_not_flagged() -> None:
    rows = [_row(row_id=7, document_date=date(2026, 3, 1), posting_date=date(2026, 3, 10))]
    assert "REVERSED_DATE" not in _codes(run_assurance(_connect(rows), LEDGER))


def test_a_negative_amount_is_a_warning() -> None:
    rows = [_row(row_id=3, amount=-250.0, debit=-250.0, credit=-250.0)]
    findings = _only(run_assurance(_connect(rows), LEDGER), "NEGATIVE_AMOUNT")

    assert findings
    assert all(finding.severity is Severity.WARNING for finding in findings)
    assert {finding.reference.column for finding in findings} == {"amount", "debit", "credit"}


def test_positive_amounts_are_not_flagged_as_negative() -> None:
    rows = [_row(row_id=3, amount=250.0)]
    assert "NEGATIVE_AMOUNT" not in _codes(run_assurance(_connect(rows), LEDGER))


def test_the_same_posting_twice_is_a_warning() -> None:
    rows = [
        _row(row_id=1, document="DOC-1", account="1100", amount=100.0),
        _row(row_id=2, document="DOC-1", account="1100", amount=100.0),
    ]
    findings = _only(run_assurance(_connect(rows), LEDGER), "DUPLICATE_POSTING")

    assert len(findings) == 1
    assert findings[0].severity is Severity.WARNING
    assert "مرتين" in findings[0].detail_ar


def test_two_different_postings_are_not_duplicates() -> None:
    rows = [
        _row(row_id=1, document="DOC-1", account="1100", amount=100.0),
        _row(row_id=2, document="DOC-2", account="1100", amount=100.0),
    ]
    assert "DUPLICATE_POSTING" not in _codes(run_assurance(_connect(rows), LEDGER))


def test_a_gap_in_the_numbering_names_the_missing_number() -> None:
    rows = [_row(row_id=index, serial=serial) for index, serial in enumerate([1, 2, 4, 5])]
    findings = _only(run_assurance(_connect(rows), LEDGER), "SEQUENCE_GAP")

    assert len(findings) == 1
    assert "3" in findings[0].detail_ar
    assert findings[0].reference.column == "serial"


def test_an_unbroken_run_of_numbers_is_not_a_gap() -> None:
    rows = [_row(row_id=index, serial=serial) for index, serial in enumerate([1, 2, 3, 4])]
    assert "SEQUENCE_GAP" not in _codes(run_assurance(_connect(rows), LEDGER))


def test_errors_come_before_warnings() -> None:
    rows = [
        _row(row_id=1, document=None, amount=500.0),
        _row(
            row_id=2,
            document="DOC-2",
            document_date=date(2026, 3, 10),
            posting_date=date(2026, 3, 1),
        ),
    ]
    severities = [finding.severity for finding in run_assurance(_connect(rows), LEDGER)]
    order = {"خطأ": 0, "تحذير": 1, "ملاحظة": 2}

    assert [order[str(severity)] for severity in severities] == sorted(
        order[str(severity)] for severity in severities
    )


def test_every_finding_is_written_in_arabic() -> None:
    rows = [
        _row(row_id=1, entry="E1", debit=100.0, credit=90.0, document=None, serial=1),
        _row(row_id=2, entry="E1", debit=100.0, credit=90.0, document=None, serial=3),
    ]
    findings = run_assurance(_connect(rows), LEDGER)

    assert findings
    for finding in findings:
        assert re.search(r"[\u0600-\u06FF]", finding.title_ar)
        assert not re.search(r"[A-Za-z]", finding.title_ar)
        # Column names are the user's own headers and may be Latin; what must not
        # appear is an English sentence from a library.
        prose = re.sub(r"«[^»]*»", "", finding.detail_ar)
        assert not re.search(r"[A-Za-z]{4,}", prose)


def test_a_screen_can_ask_for_one_family_of_checks() -> None:
    rows = [_row(row_id=1, entry="E1", debit=100.0, credit=90.0, document=None, amount=100.0)]
    findings = run_assurance(_connect(rows), LEDGER, rules=["UNBALANCED_ENTRY"])

    assert _codes(findings) == ["UNBALANCED_ENTRY"]


def test_a_rule_without_its_columns_is_skipped_rather_than_guessed() -> None:
    rows = [_row(row_id=1, entry="E1", debit=100.0, credit=90.0)]
    bare = View(name="src", debit_column="debit", credit_column="credit")

    assert "UNBALANCED_ENTRY" not in _codes(run_assurance(_connect(rows), bare))


def test_a_column_name_that_is_not_a_plain_identifier_is_refused() -> None:
    rows = [_row(row_id=1)]
    with pytest.raises(OmniValueError):
        run_assurance(_connect(rows), View(name="src; DROP TABLE src"))


def test_a_finding_serialises_to_the_fields_the_screen_reads() -> None:
    finding = Finding(
        rule_id="UNBALANCED_ENTRY",
        severity=Severity.ERROR,
        title_ar="قيد غير متوازن",
        detail_ar="تفصيل",
        reference=Reference(row=1, column="debit", amount="-10.00", key="E1"),
    )
    payload = finding.to_dict()

    assert payload["rule_id"] == "UNBALANCED_ENTRY"
    assert payload["severity"] == "خطأ"
    assert payload["reference"] == {"row": 1, "column": "debit", "amount": "-10.00", "key": "E1"}


def test_the_summary_counts_each_severity() -> None:
    rows = [
        _row(row_id=1, document=None, amount=500.0),
        _row(
            row_id=2,
            document="DOC-2",
            document_date=date(2026, 3, 10),
            posting_date=date(2026, 3, 1),
        ),
    ]
    counts = summarise(run_assurance(_connect(rows), LEDGER))

    assert counts["خطأ"] >= 1
    assert counts["تحذير"] >= 1
    assert counts["ملاحظة"] == 0


def test_every_declared_rule_runs_through_the_entry_point() -> None:
    rows = [_row(row_id=1)]
    findings = run_assurance(_connect(rows), LEDGER, rules=[rule_id for rule_id, _ in RULES])

    assert findings == []
