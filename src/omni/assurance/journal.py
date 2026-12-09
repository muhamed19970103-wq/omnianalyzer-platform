"""Journal-entry testing: the checks an auditor runs over a general ledger.

Every finding carries a code, the entry it belongs to, and a written reason. The
tests are rules, not scores: an entry is flagged when a stated condition holds,
and the condition is printed with the flag so a reviewer can disagree with it.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime, time
from decimal import Decimal, InvalidOperation
from typing import Any

#: Egypt's weekend: Friday and Saturday, with Monday as zero.
DEFAULT_WEEKEND = (4, 5)
#: A posting outside these hours is after hours.
BUSINESS_START = time(8, 0)
BUSINESS_END = time(18, 0)
#: Days between the entry date and the posting date that still count as on time.
MAX_POSTING_LAG_DAYS = 3
#: A balanced entry has two sides.
ENTRY_SIDES = 2
#: An account used fewer times than this in the whole ledger is rare.
RARE_ACCOUNT_USES = 3


@dataclass(frozen=True, slots=True)
class Entry:
    """One journal entry line, with the facts the tests read."""

    entry_id: str
    account: str
    entry_date: date
    posted_at: datetime
    debit: Decimal = Decimal("0")
    credit: Decimal = Decimal("0")
    user: str = ""
    description: str = ""

    @property
    def amount(self) -> Decimal:
        """The value of the line, whichever side it sits on."""
        return self.debit if self.debit else self.credit


@dataclass(frozen=True, slots=True)
class Finding:
    """One flagged entry, with the rule that flagged it."""

    code: str
    entry_id: str
    reason: str

    def to_dict(self) -> dict[str, str]:
        """A JSON-ready view."""
        return {"code": self.code, "entry_id": self.entry_id, "reason": self.reason}


@dataclass(frozen=True, slots=True)
class JournalReport:
    """Every finding, grouped by rule, with the counts behind them."""

    findings: tuple[Finding, ...] = field(default_factory=tuple)
    entries: int = 0
    lines: int = 0

    def by_code(self) -> dict[str, int]:
        """How many entries each rule flagged."""
        return dict(Counter(finding.code for finding in self.findings))

    def to_dict(self) -> dict[str, Any]:
        """A JSON-ready view."""
        return {
            "entries": self.entries,
            "lines": self.lines,
            "counts": self.by_code(),
            "findings": [finding.to_dict() for finding in self.findings],
        }


def _decimal(value: Any) -> Decimal:
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        return Decimal("0")


def unbalanced(entries: list[Entry]) -> list[Finding]:
    """Entries whose debits do not equal their credits."""
    totals: dict[str, list[Decimal]] = {}
    for entry in entries:
        totals.setdefault(entry.entry_id, [Decimal("0"), Decimal("0")])
        totals[entry.entry_id][0] += entry.debit
        totals[entry.entry_id][1] += entry.credit
    out = []
    for entry_id, (debits, credits) in totals.items():
        if debits != credits:
            out.append(
                Finding(
                    "unbalanced",
                    entry_id,
                    f"debits {debits} against credits {credits}, difference {debits - credits}",
                )
            )
    return out


def single_sided(entries: list[Entry]) -> list[Finding]:
    """Entries where only one side of the entry has lines."""
    sides: dict[str, set[str]] = {}
    for entry in entries:
        sides.setdefault(entry.entry_id, set())
        if entry.debit:
            sides[entry.entry_id].add("debit")
        if entry.credit:
            sides[entry.entry_id].add("credit")
    return [
        Finding("single_sided", entry_id, f"only a {sorted(side)[0]} line is present")
        for entry_id, side in sides.items()
        if len(side) < ENTRY_SIDES
    ]


def round_amounts(entries: list[Entry], *, base: int = 1000) -> list[Finding]:
    """Lines whose amount is an exact multiple of a round base."""
    step = Decimal(base)
    return [
        Finding("round_amount", entry.entry_id, f"amount {entry.amount} is a multiple of {base}")
        for entry in entries
        if entry.amount and entry.amount % step == 0
    ]


def weekend_postings(
    entries: list[Entry], *, weekend: tuple[int, ...] = DEFAULT_WEEKEND
) -> list[Finding]:
    """Entries dated on a weekend day for the jurisdiction."""
    return [
        Finding(
            "weekend_posting",
            entry.entry_id,
            f"entry date {entry.entry_date.isoformat()} "
            f"falls on weekday {entry.entry_date.weekday()}",
        )
        for entry in entries
        if entry.entry_date.weekday() in weekend
    ]


def after_hours(entries: list[Entry]) -> list[Finding]:
    """Entries posted outside business hours."""
    out = []
    for entry in entries:
        posted = entry.posted_at.time()
        if posted < BUSINESS_START or posted >= BUSINESS_END:
            out.append(
                Finding(
                    "after_hours",
                    entry.entry_id,
                    f"posted at {posted.isoformat(timespec='minutes')}, outside "
                    f"{BUSINESS_START.isoformat(timespec='minutes')} to "
                    f"{BUSINESS_END.isoformat(timespec='minutes')}",
                )
            )
    return out


def backdated(entries: list[Entry], *, max_lag_days: int = MAX_POSTING_LAG_DAYS) -> list[Finding]:
    """Entries posted long after the date they carry."""
    out = []
    for entry in entries:
        lag = (entry.posted_at.date() - entry.entry_date).days
        if lag > max_lag_days:
            out.append(
                Finding("backdated", entry.entry_id, f"posted {lag} days after the entry date")
            )
    return out


def rare_accounts(entries: list[Entry], *, minimum: int = RARE_ACCOUNT_USES) -> list[Finding]:
    """Entries on accounts that appear only a handful of times in the ledger."""
    uses = Counter(entry.account for entry in entries)
    return [
        Finding(
            "rare_account",
            entry.entry_id,
            f"account {entry.account} is used {uses[entry.account]} times",
        )
        for entry in entries
        if uses[entry.account] < minimum
    ]


def run_journal_tests(
    entries: list[Entry],
    *,
    round_base: int = 1000,
    weekend: tuple[int, ...] = DEFAULT_WEEKEND,
    rare_minimum: int = RARE_ACCOUNT_USES,
) -> JournalReport:
    """Run every journal test and collect the findings."""
    findings: list[Finding] = []
    findings += unbalanced(entries)
    findings += single_sided(entries)
    findings += round_amounts(entries, base=round_base)
    findings += weekend_postings(entries, weekend=weekend)
    findings += after_hours(entries)
    findings += backdated(entries)
    findings += rare_accounts(entries, minimum=rare_minimum)
    entry_ids = {entry.entry_id for entry in entries}
    return JournalReport(findings=tuple(findings), entries=len(entry_ids), lines=len(entries))
