"""Journal-entry testing: the checks an auditor runs over a general ledger.

Every finding carries a code, the entry it belongs to, and a written reason. The
tests are rules, not scores: an entry is flagged when a stated condition holds,
and the condition is printed with the flag so a reviewer can disagree with it.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime, time, tzinfo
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
#: A reversal is a later line that undoes an earlier one within this many days.
REVERSAL_WINDOW_DAYS = 7
#: A split needs at least two lines under the limit to add up to it.
MIN_SPLIT_LINES = 2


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
    #: The round base the round-amount test actually measured against, so the report
    #: header can say "multiples of 1,000" instead of leaving the reader to guess.
    round_base: int | None = None

    def by_code(self) -> dict[str, int]:
        """How many entries each rule flagged."""
        return dict(Counter(finding.code for finding in self.findings))

    def to_dict(self) -> dict[str, Any]:
        """A JSON-ready view."""
        return {
            "entries": self.entries,
            "lines": self.lines,
            "round_base": self.round_base,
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
    out = []
    for entry_id, side in sides.items():
        if len(side) >= ENTRY_SIDES:
            continue
        # A line of zero on both sides carries no side at all. Reading
        # ``sorted(side)[0]`` on that empty set raised IndexError, so a ledger
        # with one zero-amount memo line could not be tested at all.
        reason = (
            f"only a {sorted(side)[0]} line is present"
            if side
            else "neither side carries an amount: no debit and no credit line"
        )
        out.append(Finding("single_sided", entry_id, reason))
    return out


def round_amounts(entries: list[Entry], *, base: int = 1000) -> list[Finding]:
    """Lines whose amount is an exact multiple of a round base."""
    step = Decimal(base)
    return [
        Finding(
            "round_amount",
            entry.entry_id,
            f"amount {entry.amount} is a multiple of {base}, the round base measured",
        )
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


def _business_clock(posted_at: datetime, business_tz: tzinfo | None) -> time:
    """The wall clock of a posting, read in the timezone business hours are stated in.

    A posting stamped ``17:00+00:00`` is 19:00 in Cairo. Reading ``.time()`` off it
    gives 17:00, which is inside business hours, so a late posting looked on time
    and an early one looked late. A naive timestamp is taken as already local,
    which is what an export without an offset means.
    """
    if posted_at.tzinfo is None:
        return posted_at.time()
    zone = business_tz if business_tz is not None else datetime.now().astimezone().tzinfo
    return posted_at.astimezone(zone).time()


def after_hours(entries: list[Entry], *, business_tz: tzinfo | None = None) -> list[Finding]:
    """Entries posted outside business hours, read in the declared timezone.

    ``business_tz`` is the zone the business hours are stated in. When it is not
    given, the machine's local zone is used for a timestamp that carries an offset,
    because that is the clock the hours were written against.
    """
    out = []
    for entry in entries:
        posted = _business_clock(entry.posted_at, business_tz)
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


def reversals(entries: list[Entry], *, window_days: int = REVERSAL_WINDOW_DAYS) -> list[Finding]:
    """A later line that exactly undoes an earlier one on the same account.

    A reversal is not an error by itself; a reversal nobody can pair with its
    original, or one that lands near a period end, is what an auditor reads first.
    The finding names both lines, so the pair can be checked rather than guessed.
    """
    if window_days < 0:
        raise ValueError("window_days cannot be negative")
    ordered = sorted(entries, key=lambda entry: (entry.entry_date, entry.entry_id))
    standing: dict[tuple[str, Decimal], tuple[Entry, str]] = {}
    out: list[Finding] = []
    for entry in ordered:
        amount = entry.amount
        if amount == 0:
            continue
        side = "debit" if entry.debit else "credit"
        key = (entry.account, amount)
        original = standing.get(key)
        if original is None:
            standing[key] = (entry, side)
            continue
        original_entry, original_side = original
        lag = (entry.entry_date - original_entry.entry_date).days
        # The two lines of one entry are the two sides of the same posting, not a
        # reversal of it: an entry that debits and credits the same account would
        # otherwise pair with itself and every such entry became a finding.
        if (
            original_entry.entry_id != entry.entry_id
            and original_side != side
            and 0 <= lag <= window_days
        ):
            out.append(
                Finding(
                    "reversal",
                    entry.entry_id,
                    f"{amount} on account {entry.account} undoes entry "
                    f"{original_entry.entry_id} of {original_entry.entry_date.isoformat()}, "
                    f"{lag} day(s) later",
                )
            )
            del standing[key]
    return out


def split_entries(entries: list[Entry], *, threshold: Decimal) -> list[Finding]:
    """Lines that each sit under an approval limit but together pass it.

    The shape is a payment split across lines on one account by one user on one
    day, where every line is below the limit that would have needed a second
    signature. Splits spread over several days are not caught here, and the
    finding says what it measured so a reviewer knows that.
    """
    limit = Decimal(str(threshold))
    if limit <= 0:
        raise ValueError("threshold must be positive")
    groups: dict[tuple[str, str, date], list[Entry]] = {}
    for entry in entries:
        if entry.amount <= 0 or entry.amount >= limit:
            continue
        groups.setdefault((entry.account, entry.user, entry.entry_date), []).append(entry)
    out: list[Finding] = []
    for (account, user, day), members in sorted(groups.items()):
        if len(members) < MIN_SPLIT_LINES:
            continue
        total = sum((member.amount for member in members), Decimal("0"))
        if total < limit:
            continue
        out.append(
            Finding(
                "split_transaction",
                members[0].entry_id,
                f"{len(members)} lines on account {account} by {user or 'an unnamed user'} "
                f"on {day.isoformat()} each under {limit} and together {total}, "
                f"which passes the limit",
            )
        )
    return out


def run_journal_tests(
    entries: list[Entry],
    *,
    round_base: int = 1000,
    weekend: tuple[int, ...] = DEFAULT_WEEKEND,
    rare_minimum: int = RARE_ACCOUNT_USES,
    reversal_window_days: int = REVERSAL_WINDOW_DAYS,
    approval_limit: Decimal | None = None,
    business_tz: tzinfo | None = None,
) -> JournalReport:
    """Run every journal test and collect the findings.

    ``approval_limit`` turns on the split-transaction test; without a declared
    limit there is no line to split a payment under, so the test does not run and
    says nothing rather than guessing one.
    """
    findings: list[Finding] = []
    findings += unbalanced(entries)
    findings += single_sided(entries)
    findings += round_amounts(entries, base=round_base)
    findings += weekend_postings(entries, weekend=weekend)
    findings += after_hours(entries, business_tz=business_tz)
    findings += backdated(entries)
    findings += rare_accounts(entries, minimum=rare_minimum)
    findings += reversals(entries, window_days=reversal_window_days)
    if approval_limit is not None:
        findings += split_entries(entries, threshold=approval_limit)
    entry_ids = {entry.entry_id for entry in entries}
    return JournalReport(
        findings=tuple(findings),
        entries=len(entry_ids),
        lines=len(entries),
        round_base=round_base,
    )
