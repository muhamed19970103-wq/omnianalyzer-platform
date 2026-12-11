"""The assurance checks the screen calls: one rule, one flagged row, one clean run.

Each rule gets two tables: one that contains the problem and one that does not.
A rule that fires on both is not a check, it is noise, and the clean table is
what proves the difference.
"""

from __future__ import annotations

import random
import re
from dataclasses import replace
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
    _identifier,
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


def test_a_duplicate_says_which_columns_matched() -> None:
    """A duplicate finding names its key, so the auditor can see what "the same" meant."""
    rows = [
        _row(row_id=1, document="DOC-1", account="1100", amount=100.0),
        _row(row_id=2, document="DOC-1", account="1100", amount=100.0),
    ]
    findings = _only(run_assurance(_connect(rows), LEDGER), "DUPLICATE_POSTING")

    assert "المفتاح اللي اتطابق" in findings[0].detail_ar
    for role in ("رقم المستند", "الحساب", "المبلغ"):
        assert role in findings[0].detail_ar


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


def test_a_hostile_view_name_is_quoted_into_one_identifier() -> None:
    """اسم فيه `;` بيتقتبس كمعرّف واحد: الجدول الحقيقي بيفضل مكانه.

    قبل كده المحرك كان بيرفض الاسم، وده كان بيقفل الشاشة على ملف أسماء أعمدته
    عربية فيها مسافات. الرفض مش هو اللي بيحمي: الاقتباس هو اللي بيحمي، والاسم
    المشوّه بيوصل قاعدة البيانات كاسم جدول مش موجود.
    """
    rows = [_row(row_id=1)]
    connection = _connect(rows)
    connection.execute("CREATE TABLE survivor AS SELECT 1 AS x")
    run_assurance(connection, View(name="src; DROP TABLE survivor"))
    assert connection.execute("SELECT count(*) FROM survivor").fetchone()[0] == 1
    assert _identifier("src; DROP TABLE survivor") == '"src; DROP TABLE survivor"'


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


class TestSequenceGapFromTheDeclaredStart:
    """Only numbers at or after the declared start are the series being checked.

    The present count was taken over the whole column, so documents numbered below
    the declared start paid for missing ones above it: a series starting at 100
    with 1 to 50 and 100 to 150 present reported no gap at all, though 51 to 99
    were missing.
    """

    def _table(self, numbers: list[int]) -> duckdb.DuckDBPyConnection:
        connection = duckdb.connect(":memory:")
        connection.execute("CREATE TABLE src(serial BIGINT)")
        connection.executemany("INSERT INTO src VALUES (?)", [(number,) for number in numbers])
        return connection

    def test_numbers_below_the_start_do_not_hide_a_gap(self) -> None:
        """Three numbers are missing above the start, and 50 documents sit below it.

        Counting every present number paid for the three missing ones with the 50
        documents numbered below the declared start, so the gap was reported as
        minus forty-seven and the finding disappeared.
        """
        connection = self._table([*range(1, 51), 100, 101, 105])
        view = View(name="src", sequence_column="serial", sequence_start=100)
        findings = run_assurance(connection, view, rules=["SEQUENCE_GAP"], today=date(2026, 3, 1))
        assert len(findings) == 1
        assert "3 رقم ناقص" in findings[0].detail_ar
        assert "102" in findings[0].detail_ar
        assert findings[0].reference.key == "102"

    def test_a_complete_series_from_the_start_has_no_gap(self) -> None:
        """1 to 150 with a start of 100 still holds every number from 100 up."""
        connection = self._table(list(range(1, 151)))
        view = View(name="src", sequence_column="serial", sequence_start=100)
        assert run_assurance(connection, view, rules=["SEQUENCE_GAP"], today=date(2026, 3, 1)) == []

    def test_the_finding_names_numbers_below_the_start(self) -> None:
        """Numbers below the start are reported as outside the measured range."""
        connection = self._table([*range(1, 11), 100, 105])
        view = View(name="src", sequence_column="serial", sequence_start=100)
        findings = run_assurance(connection, view, rules=["SEQUENCE_GAP"], today=date(2026, 3, 1))
        assert len(findings) == 1
        assert "أقدم من" in findings[0].detail_ar


class TestBenfordNeedsTwoSignals:
    """A band verdict alone is not enough to put a finding on the screen.

    The deviation bands are fixed widths calibrated on large samples. On 120
    log-uniform amounts (a Benford-shaped draw) the band says nonconformity while
    the chi-square does not reject at 5%, so the old rule flagged a conforming
    column. The rule now needs the statistic to reject as well.
    """

    def _amounts_table(self, amounts: list[float]) -> duckdb.DuckDBPyConnection:
        connection = duckdb.connect(":memory:")
        connection.execute("CREATE TABLE src(amount DOUBLE, debit DOUBLE)")
        connection.executemany(
            "INSERT INTO src VALUES (?, ?)", [(amount, amount) for amount in amounts]
        )
        return connection

    def test_a_conforming_small_sample_is_not_flagged(self) -> None:
        """120 log-uniform amounts: p above 5%, so no finding."""
        generator = random.Random(4)  # noqa: S311 - a fixed fixture, not a draw
        amounts = [10 ** generator.uniform(0, 2.2) for _ in range(120)]
        connection = self._amounts_table(amounts)
        view = View(name="src", amount_column="amount", debit_column="debit")
        findings = run_assurance(
            connection, view, rules=["BENFORD_DEVIATION"], today=date(2026, 3, 1)
        )
        assert findings == []

    def test_a_distribution_that_really_is_not_benford_is_still_flagged(self) -> None:
        """Amounts spread evenly across a band are not money, and the rule says so."""
        generator = random.Random(11)  # noqa: S311 - a fixed fixture, not a draw
        amounts = [generator.uniform(10, 99000) for _ in range(2000)]
        connection = self._amounts_table(amounts)
        view = View(name="src", amount_column="amount", debit_column="debit")
        findings = run_assurance(
            connection, view, rules=["BENFORD_DEVIATION"], today=date(2026, 3, 1)
        )
        assert len(findings) == 1
        assert findings[0].rule_id == "BENFORD_DEVIATION"


class TestStatedTotalConflict:
    """A stated total written with two different values is a finding of its own.

    The mismatch rule used ``max(total)``, so a group that stated 1,000 on one row
    and 1,200 on another was compared against the larger number and the smaller one
    was never mentioned: a silent choice between two values. Now the conflict is
    reported by its own rule, and the mismatch rule leaves that group alone.
    """

    def _rows(self) -> list[dict[str, Any]]:
        return [
            {**CLEAN, "row_id": 1, "group_name": "G1", "stated_total": 1000.0, "detail": 600.0},
            {**CLEAN, "row_id": 2, "group_name": "G1", "stated_total": 1200.0, "detail": 600.0},
        ]

    def test_two_stated_values_are_reported_as_a_conflict(self) -> None:
        """The finding names the group, the two values and the gap between them."""
        findings = [
            finding
            for finding in run_assurance(_connect(self._rows()), LEDGER)
            if finding.rule_id == "TOTAL_CONFLICT"
        ]
        assert len(findings) == 1
        assert findings[0].severity is Severity.ERROR
        assert findings[0].reference.key == "G1"
        assert findings[0].reference.amount == "200.00"
        assert "2 قيمة" in findings[0].detail_ar

    def test_the_mismatch_rule_does_not_choose_a_value(self) -> None:
        """A conflicted group is not also measured against one of its totals."""
        codes = [finding.rule_id for finding in run_assurance(_connect(self._rows()), LEDGER)]
        assert "TOTAL_CONFLICT" in codes
        assert "TOTAL_MISMATCH" not in codes

    def test_one_stated_value_repeated_is_not_a_conflict(self) -> None:
        """The same total on every row of the group is the normal case."""
        rows = [
            {**CLEAN, "row_id": 1, "group_name": "G1", "stated_total": 900.0, "detail": 400.0},
            {**CLEAN, "row_id": 2, "group_name": "G1", "stated_total": 900.0, "detail": 500.0},
        ]
        codes = [finding.rule_id for finding in run_assurance(_connect(rows), LEDGER)]
        assert "TOTAL_CONFLICT" not in codes


class TestOffHoursOnAStampedTimestamp:
    """The after-hours check has to survive the column type a database hands over.

    A posting column is usually a timestamp with time zone. Selecting that value
    back into Python needs pytz, which the app does not ship, and casting it to a
    time is not implemented at all, so the rule failed on both counts and reported
    the failure as a wrong column name.
    """

    def _stamped(self, zone: str | None = None) -> tuple[duckdb.DuckDBPyConnection, View]:
        connection = duckdb.connect()
        connection.execute("SET TimeZone='UTC'")
        connection.execute(
            "CREATE TABLE src AS SELECT * FROM (VALUES "
            "(1, TIMESTAMPTZ '2026-03-02 17:00:00+00'), "
            "(2, TIMESTAMPTZ '2026-03-02 07:00:00+00')) t(row_id, posted)"
        )
        view = View(
            name="src",
            row_column="row_id",
            posting_time_column="posted",
            workday_start=8,
            workday_end=18,
            workday_tz=zone,
        )
        return connection, view

    def test_a_stamped_posting_column_is_checked_not_refused(self) -> None:
        """The rule runs on a timestamp with time zone and flags the late posting."""
        connection, view = self._stamped()
        findings = run_assurance(connection, view, rules=["OFF_HOURS_POSTING"])

        assert [finding.rule_id for finding in findings] == ["OFF_HOURS_POSTING"]
        assert "07:00" in findings[0].detail_ar

    def test_a_declared_zone_reads_the_client_clock(self) -> None:
        """17:00 UTC is 19:00 in Cairo, so the late posting is the other row."""
        connection, view = self._stamped("Africa/Cairo")
        findings = run_assurance(connection, view, rules=["OFF_HOURS_POSTING"])

        assert "19:00" in findings[0].detail_ar

    def test_the_session_zone_is_put_back(self) -> None:
        """Setting the clock for one rule does not change it for the next."""
        connection, view = self._stamped("Africa/Cairo")
        run_assurance(connection, view, rules=["OFF_HOURS_POSTING"])

        assert connection.execute("SELECT current_setting('TimeZone')").fetchall()[0][0] == "UTC"

    def test_a_made_up_zone_is_refused(self) -> None:
        """A bad zone name is an error naming the zone, not a silent UTC run."""
        connection, view = self._stamped("Africa/Cairoo")
        with pytest.raises(OmniValueError, match="not a known timezone"):
            run_assurance(connection, view, rules=["OFF_HOURS_POSTING"])


class TestStampedDateColumns:
    """Date rules read a stamped column as text instead of failing on it.

    A document or posting date that arrives as a timestamp with time zone could not
    be handed back to Python without pytz, so the rules that report on those dates
    raised a generic column-name error and never ran.
    """

    def _stamped(self) -> tuple[duckdb.DuckDBPyConnection, View]:
        connection = duckdb.connect()
        connection.execute("SET TimeZone='UTC'")
        connection.execute(
            "CREATE TABLE src AS SELECT * FROM (VALUES "
            "(1, 'DOC-1', '1100', 100.0, TIMESTAMPTZ '2026-01-01 09:00:00+00', "
            "TIMESTAMPTZ '2026-03-02 09:00:00+00'), "
            "(2, 'DOC-1', '1100', 100.0, TIMESTAMPTZ '2026-01-01 09:00:00+00', "
            "TIMESTAMPTZ '2026-03-02 09:00:00+00')) "
            "t(row_id, doc, account, amount, doc_date, post_date)"
        )
        view = View(
            name="src",
            row_column="row_id",
            document_column="doc",
            account_column="account",
            amount_column="amount",
            document_date_column="doc_date",
            posting_date_column="post_date",
        )
        return connection, view

    def test_a_late_posting_is_reported_on_stamped_dates(self) -> None:
        """Sixty days between document and posting is late, and the rule runs."""
        connection, view = self._stamped()
        findings = run_assurance(connection, view, rules=["LATE_POSTING"])
        assert len(findings) == 2

    def test_a_duplicate_posting_is_reported_on_stamped_dates(self) -> None:
        """The duplicate key includes the stamped date and still groups."""
        connection, view = self._stamped()
        findings = run_assurance(connection, view, rules=["DUPLICATE_POSTING"])
        assert len(findings) == 1
        assert "DOC-1" in findings[0].detail_ar


class TestRoundBaseIsDeclared:
    """The round-amount check says which base it measured against."""

    def test_the_default_base_is_named_in_the_finding(self) -> None:
        """The reader is told the check looked for multiples of 1,000."""
        findings = _only(run_assurance(_connect([_row(amount=5000.0)]), LEDGER), "ROUND_AMOUNT")
        assert "1000" in findings[0].detail_ar

    def test_a_declared_base_is_used_and_named(self) -> None:
        """A base of 500 finds a 500.00 movement that the default base does not."""
        view = replace(LEDGER, round_base=500)
        findings = run_assurance(_connect([_row(amount=500.0)]), view, rules=["ROUND_AMOUNT"])
        assert len(findings) == 1
        assert "500" in findings[0].detail_ar

    def test_a_base_below_ten_is_refused(self) -> None:
        """A base of one would flag every amount, so it is an error."""
        with pytest.raises(OmniValueError, match="round_base"):
            run_assurance(_connect([_row(amount=500.0)]), replace(LEDGER, round_base=1))
