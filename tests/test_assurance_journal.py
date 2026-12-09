"""Journal-entry tests: each rule fires on the entry it describes."""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal

from omni.assurance.journal import (
    DEFAULT_WEEKEND,
    Entry,
    after_hours,
    backdated,
    rare_accounts,
    round_amounts,
    run_journal_tests,
    single_sided,
    unbalanced,
    weekend_postings,
)


def entry(
    entry_id: str,
    *,
    debit: str = "0",
    credit: str = "0",
    day: date = date(2026, 3, 2),
    posted: datetime = datetime(2026, 3, 2, 10, 0, tzinfo=UTC),
    account: str = "1100",
    user: str = "u1",
) -> Entry:
    """A journal line with sensible defaults, so each test sets one thing."""
    return Entry(
        entry_id=entry_id,
        account=account,
        entry_date=day,
        posted_at=posted,
        debit=Decimal(debit),
        credit=Decimal(credit),
        user=user,
    )


class TestBalance:
    """Debits must equal credits per entry."""

    def test_a_balanced_entry_passes(self) -> None:
        """One debit line and one credit line of the same amount."""
        lines = [entry("E1", debit="100"), entry("E1", credit="100")]
        assert unbalanced(lines) == []

    def test_an_unbalanced_entry_names_the_difference(self) -> None:
        """The finding carries both totals and the gap between them."""
        lines = [entry("E1", debit="100"), entry("E1", credit="90")]
        findings = unbalanced(lines)
        assert len(findings) == 1
        assert "difference 10" in findings[0].reason

    def test_a_one_sided_entry_is_flagged(self) -> None:
        """An entry with only a debit line is not a complete entry."""
        findings = single_sided([entry("E1", debit="100")])
        assert findings[0].code == "single_sided"


class TestAmounts:
    """Round amounts are named with the base."""

    def test_a_multiple_of_a_thousand_is_flagged(self) -> None:
        """5,000 is a round number at base 1,000."""
        findings = round_amounts([entry("E1", debit="5000")])
        assert len(findings) == 1
        assert "multiple of 1000" in findings[0].reason

    def test_a_non_multiple_is_not_flagged(self) -> None:
        """5,001 is not."""
        assert round_amounts([entry("E1", debit="5001")]) == []


class TestDates:
    """Weekend, after-hours and back-dated postings."""

    def test_friday_is_a_weekend_in_egypt(self) -> None:
        """Friday (weekday 4) is flagged with the default weekend."""
        findings = weekend_postings([entry("E1", day=date(2026, 3, 6))])
        assert findings[0].code == "weekend_posting"

    def test_monday_is_not_a_weekend(self) -> None:
        """Monday (weekday 0) passes."""
        assert weekend_postings([entry("E1", day=date(2026, 3, 2))]) == []

    def test_posting_after_hours_is_flagged(self) -> None:
        """22:30 is outside 08:00 to 18:00."""
        findings = after_hours([entry("E1", posted=datetime(2026, 3, 2, 22, 30, tzinfo=UTC))])
        assert findings[0].code == "after_hours"

    def test_a_late_posting_is_backdated(self) -> None:
        """Ten days between the entry date and the posting date is late."""
        findings = backdated(
            [
                entry(
                    "E1",
                    day=date(2026, 3, 1),
                    posted=datetime(2026, 3, 11, 10, 0, tzinfo=UTC),
                )
            ]
        )
        assert findings[0].code == "backdated"
        assert "10 days" in findings[0].reason

    def test_a_posting_within_the_lag_passes(self) -> None:
        """Two days is inside the three-day lag."""
        assert (
            backdated(
                [
                    entry(
                        "E1",
                        day=date(2026, 3, 1),
                        posted=datetime(2026, 3, 3, 10, 0, tzinfo=UTC),
                    )
                ]
            )
            == []
        )


class TestRareAccounts:
    """Accounts used once or twice in the ledger are named."""

    def test_an_account_used_once_is_rare(self) -> None:
        """One use is below the minimum of three."""
        lines = [entry("E1", debit="10", account="9999"), entry("E2", debit="10", account="1100")]
        findings = rare_accounts(lines)
        assert {finding.entry_id for finding in findings} == {"E1", "E2"}

    def test_an_account_used_enough_times_is_not_rare(self) -> None:
        """Three uses reach the minimum."""
        lines = [entry(f"E{index}", debit="10") for index in range(3)]
        assert rare_accounts(lines) == []


class TestReport:
    """The report counts findings by rule."""

    def test_the_report_groups_by_code(self) -> None:
        """Counts and findings come from the same pass."""
        lines = [
            entry("E1", debit="5000", day=date(2026, 3, 6)),
            entry("E2", debit="100"),
            entry("E2", credit="90"),
        ]
        report = run_journal_tests(lines)
        counts = report.by_code()
        assert counts["unbalanced"] == 2
        assert counts["round_amount"] == 1
        assert counts["weekend_posting"] == 1
        assert report.entries == 2
        assert report.lines == 3

    def test_a_clean_ledger_has_no_findings(self) -> None:
        """Two balanced, unremarkable entries produce nothing."""
        lines = [
            entry("E1", debit="1234", account="1100"),
            entry("E1", credit="1234", account="4100"),
            entry("E2", debit="5678", account="1100"),
            entry("E2", credit="5678", account="4100"),
            entry("E3", debit="910", account="1100"),
            entry("E3", credit="910", account="4100"),
        ]
        report = run_journal_tests(lines)
        assert report.findings == ()

    def test_the_report_is_json_ready(self) -> None:
        """Counts survive the dict form."""
        payload = run_journal_tests([entry("E1", debit="5000")]).to_dict()
        assert payload["counts"]["round_amount"] == 1
        assert isinstance(payload["findings"], list)


def test_default_weekend_is_friday_and_saturday() -> None:
    """The jurisdiction default is declared, not guessed per call."""
    assert DEFAULT_WEEKEND == (4, 5)
