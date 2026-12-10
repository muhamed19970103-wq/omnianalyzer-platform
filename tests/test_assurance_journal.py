"""Journal-entry tests: each rule fires on the entry it describes."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta, timezone
from decimal import Decimal

import pytest

from omni.assurance.journal import (
    DEFAULT_WEEKEND,
    Entry,
    after_hours,
    backdated,
    rare_accounts,
    reversals,
    round_amounts,
    run_journal_tests,
    single_sided,
    split_entries,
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


class TestZeroAmountLine:
    """A line of zero on both sides is a finding, not a crash.

    The single-sided test read ``sorted(side)[0]`` on the set of sides an entry
    had; a zero-amount line put no side in the set, so the empty set raised
    IndexError and the whole ledger could not be tested at all.
    """

    def test_a_zero_amount_line_is_reported_not_raised(self) -> None:
        """The entry is named, with a reason that says what was missing."""
        findings = single_sided([entry("E1", debit="0", credit="0")])
        assert len(findings) == 1
        assert findings[0].code == "single_sided"
        assert "no debit and no credit" in findings[0].reason

    def test_a_zero_amount_line_does_not_stop_the_whole_report(self) -> None:
        """The other rules still run on the same ledger."""
        lines = [
            entry("E1", debit="0", credit="0"),
            entry("E2", debit="5000"),
            entry("E2", credit="5000"),
        ]
        report = run_journal_tests(lines)
        assert report.by_code()["single_sided"] == 1
        assert report.lines == 3


class TestReversals:
    """A later line that exactly undoes an earlier one on the same account."""

    def test_a_paired_reversal_names_both_lines(self) -> None:
        """Debit 5,000 and a credit 5,000 three days later are one reversal."""
        lines = [
            entry("E1", debit="5000", account="1100", day=date(2026, 3, 2)),
            entry("E2", credit="5000", account="1100", day=date(2026, 3, 5)),
        ]
        findings = reversals(lines)
        assert len(findings) == 1
        assert findings[0].code == "reversal"
        assert "E1" in findings[0].reason
        assert findings[0].entry_id == "E2"

    def test_the_two_lines_of_one_entry_are_not_a_reversal(self) -> None:
        """A debit and a credit of the same amount inside one entry balance it."""
        lines = [
            entry("E1", debit="5000", account="4100", day=date(2026, 3, 2)),
            entry("E1", credit="5000", account="4100", day=date(2026, 3, 2)),
        ]
        assert reversals(lines) == []

    def test_the_same_amount_on_another_account_is_not_a_reversal(self) -> None:
        """Two accounts moving the same amount are two movements."""
        lines = [
            entry("E1", debit="5000", account="1100", day=date(2026, 3, 2)),
            entry("E2", credit="5000", account="4100", day=date(2026, 3, 3)),
        ]
        assert reversals(lines) == []

    def test_a_late_reversal_is_outside_the_window(self) -> None:
        """The window is declared, and a line outside it is not paired."""
        lines = [
            entry("E1", debit="5000", account="1100", day=date(2026, 3, 2)),
            entry("E2", credit="5000", account="1100", day=date(2026, 4, 2)),
        ]
        assert reversals(lines, window_days=7) == []
        assert len(reversals(lines, window_days=60)) == 1

    def test_the_window_cannot_be_negative(self) -> None:
        """A negative window has no meaning."""
        with pytest.raises(ValueError, match="negative"):
            reversals([entry("E1", debit="1")], window_days=-1)


class TestSplitTransactions:
    """Lines each under an approval limit that together pass it."""

    LIMIT = Decimal("10000")

    def _lines(self, amounts: list[str], *, user: str = "u1", account: str = "5100") -> list[Entry]:
        return [
            entry(f"E{index}", debit=amount, account=account, user=user)
            for index, amount in enumerate(amounts, start=1)
        ]

    def test_three_lines_under_the_limit_that_add_up_to_it_are_flagged(self) -> None:
        """6,000 + 6,000 = 12,000 against a limit of 10,000, each line under it."""
        findings = split_entries(self._lines(["6000", "6000"]), threshold=self.LIMIT)
        assert len(findings) == 1
        assert findings[0].code == "split_transaction"
        assert "12000" in findings[0].reason

    def test_one_line_over_the_limit_is_not_a_split(self) -> None:
        """A payment that passes the limit on its own needs no second signature."""
        assert split_entries(self._lines(["12000"]), threshold=self.LIMIT) == []

    def test_lines_together_under_the_limit_are_not_a_split(self) -> None:
        """Two small lines that stay under the limit are two small lines."""
        assert split_entries(self._lines(["1000", "2000"]), threshold=self.LIMIT) == []

    def test_different_users_are_not_one_split(self) -> None:
        """The rule is one account, one user, one day."""
        lines = [
            entry("E1", debit="6000", account="5100", user="u1"),
            entry("E2", debit="6000", account="5100", user="u2"),
        ]
        assert split_entries(lines, threshold=self.LIMIT) == []

    def test_the_limit_is_what_turns_the_test_on(self) -> None:
        """Without a declared limit there is no line to split a payment under."""
        lines = self._lines(["6000", "6000"])
        assert run_journal_tests(lines).by_code().get("split_transaction") is None
        report = run_journal_tests(lines, approval_limit=self.LIMIT)
        assert report.by_code()["split_transaction"] == 1

    def test_a_limit_below_one_is_refused(self) -> None:
        """A limit of zero would flag every line."""
        with pytest.raises(ValueError, match="positive"):
            split_entries(self._lines(["1"]), threshold=Decimal("0"))


class TestAfterHoursTimezone:
    """Business hours are a local clock, not the offset the export happened to use.

    A posting stamped 17:00+00:00 is 19:00 in Cairo. Reading the clock off the
    timestamp as stored said it was inside business hours, so a late posting looked
    on time, and a 09:00 Cairo posting stored as 07:00+00:00 looked late.
    """

    CAIRO = timezone(timedelta(hours=2))

    def _entry(self, entry_id: str, posted: datetime) -> Entry:
        return Entry(entry_id, "1100", date(2026, 3, 2), posted, Decimal("100"), Decimal("0"))

    def test_a_late_posting_stamped_in_utc_is_flagged(self) -> None:
        """19:00 Cairo stored as 17:00 UTC is after hours."""
        late = self._entry("JE-1", datetime(2026, 3, 2, 17, 0, tzinfo=UTC))
        assert [finding.entry_id for finding in after_hours([late], business_tz=self.CAIRO)] == [
            "JE-1"
        ]

    def test_an_on_time_posting_stamped_in_utc_is_not_flagged(self) -> None:
        """09:00 Cairo stored as 07:00 UTC is inside business hours."""
        early = self._entry("JE-2", datetime(2026, 3, 2, 7, 0, tzinfo=UTC))
        assert after_hours([early], business_tz=self.CAIRO) == []

    def test_a_naive_posting_is_read_as_local(self) -> None:
        """An export without an offset already carries the local clock."""
        naive = self._entry("JE-3", datetime(2026, 3, 2, 19, 0))  # noqa: DTZ001 - testing a naive stamp
        assert [finding.entry_id for finding in after_hours([naive])] == ["JE-3"]

    def test_the_run_passes_the_declared_zone_through(self) -> None:
        """run_journal_tests hands the zone to the rule, so the report is right."""
        late = self._entry("JE-4", datetime(2026, 3, 2, 17, 0, tzinfo=UTC))
        report = run_journal_tests([late], business_tz=self.CAIRO)
        assert report.by_code().get("after_hours") == 1


def test_the_report_states_the_round_base_it_used() -> None:
    """The header says multiples of what, so 1 in 4 caught is not a silent gap."""
    rows = [entry("E1", debit="5000", credit="0"), entry("E2", debit="500", credit="0")]
    report = run_journal_tests(rows, round_base=1000)
    assert report.round_base == 1000
    assert report.to_dict()["round_base"] == 1000
    assert report.by_code().get("round_amount") == 1
    narrowed = run_journal_tests(rows, round_base=100)
    assert narrowed.round_base == 100
    assert narrowed.by_code().get("round_amount") == 2
