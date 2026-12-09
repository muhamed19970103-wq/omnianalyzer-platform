"""A declared, seeded ledger with planted fraud, and the detection rate it measures.

The data here is generated, never real. Every planted error is recorded in ``truth``
by entry id, so a detector's hit rate is measured against a known answer rather than
against an opinion. The rates are parameters, printed with the corpus, so a report
can say exactly what was planted.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from omni.assurance.journal import Entry, run_journal_tests
from omni.assurance.vendors import Vendor, related_party_indicators

#: The planted rates main fixed for this phase.
DEFAULT_RATES: dict[str, float] = {
    "unbalanced": 0.03,
    "round_amount": 0.05,
    "weekend_posting": 0.02,
    "backdated": 0.02,
    "related_party": 0.01,
}
#: Accounts that appear often enough not to be flagged as rare.
COMMON_ACCOUNTS = ("1100", "4100", "2100", "5100")
#: A Monday in March 2026, used as the base date for generated entries.
BASE_DATE = date(2026, 3, 2)


def _weekdays(count: int) -> list[date]:
    """``count`` consecutive working days, skipping Egypt's Friday and Saturday.

    A clean ledger must not contain weekend postings, otherwise the weekend test
    would flag the baseline and the measured detection rate would mean nothing.
    """
    days: list[date] = []
    day = BASE_DATE
    while len(days) < count:
        if day.weekday() not in (4, 5):
            days.append(day)
        day += timedelta(days=1)
    return days


@dataclass(frozen=True, slots=True)
class GeneratedLedger:
    """The generated entries, the vendor records and the planted truth."""

    entries: tuple[Entry, ...]
    vendors: tuple[Vendor, ...]
    people: tuple[Vendor, ...]
    truth: dict[str, set[str]] = field(default_factory=dict)
    rates: dict[str, float] = field(default_factory=dict)
    seed: int = 0

    def spec(self) -> dict[str, object]:
        """What was generated, for the report."""
        return {
            "generated": True,
            "seed": self.seed,
            "entries": len(self.entries),
            "vendors": len(self.vendors),
            "people": len(self.people),
            "rates": dict(self.rates),
            "planted": {name: len(ids) for name, ids in self.truth.items()},
        }


def build_ledger(
    seed: int = 20260302, *, entries: int = 600, rates: dict[str, float] | None = None
) -> GeneratedLedger:
    """Build a clean ledger and plant the declared share of each error type."""
    table = dict(DEFAULT_RATES if rates is None else rates)
    generator = random.Random(seed)  # noqa: S311 - reproducibility needs a plain PRNG
    rows: list[Entry] = []
    truth: dict[str, set[str]] = {name: set() for name in table}
    count = entries
    days = _weekdays(20)
    for index in range(count):
        entry_id = f"JE-{index + 1:05d}"
        amount = Decimal(generator.randrange(1_234, 98_765)) / Decimal(100)
        account = COMMON_ACCOUNTS[index % len(COMMON_ACCOUNTS)]
        day = days[index % len(days)]
        posted = datetime(day.year, day.month, day.day, 10, 0, tzinfo=UTC)
        rows.append(
            Entry(
                entry_id=entry_id,
                account=account,
                entry_date=day,
                posted_at=posted,
                debit=amount,
                user=f"u{index % 5}",
            )
        )
        rows.append(
            Entry(
                entry_id=entry_id,
                account="4100",
                entry_date=day,
                posted_at=posted,
                credit=amount,
                user=f"u{index % 5}",
            )
        )
    chosen = set()
    for name, share in table.items():
        planted = max(1, int(count * share))
        for _ in range(planted):
            while True:
                pick = generator.randrange(count)
                if (name, pick) not in chosen:
                    chosen.add((name, pick))
                    break
            entry_id = f"JE-{pick + 1:05d}"
            rows = _plant(rows, entry_id, name, generator)
            truth[name].add(entry_id)
    vendors = tuple(
        Vendor(
            f"V{index + 1:04d}",
            f"مورد رقم {index + 1}",
            iban=f"EG3800190005000000002{index + 1:06d}",
        )
        for index in range(20)
    )
    people = tuple(
        Vendor(
            f"E{index + 1:03d}",
            f"موظف رقم {index + 1}",
            iban=f"EG3800190005000000009{index + 1:06d}",
        )
        for index in range(10)
    )
    related = max(1, int(len(people) * table["related_party"])) if "related_party" in table else 0
    people = tuple(
        Vendor(person.vendor_id, person.name, iban=vendors[index].iban)
        if index < related
        else person
        for index, person in enumerate(people)
    )
    if related:
        truth["related_party"] = {f"E{index + 1:03d}" for index in range(related)}
    return GeneratedLedger(
        entries=tuple(rows),
        vendors=vendors,
        people=people,
        truth=truth,
        rates=table,
        seed=seed,
    )


def _plant(rows: list[Entry], entry_id: str, name: str, generator: random.Random) -> list[Entry]:
    """Rewrite the two lines of one entry so that the named error is present."""
    out: list[Entry] = []
    for row in rows:
        if row.entry_id != entry_id:
            out.append(row)
            continue
        if name == "unbalanced":
            # Short the credit side by one piastre so the entry no longer balances.
            if row.credit:
                out.append(
                    Entry(
                        row.entry_id,
                        row.account,
                        row.entry_date,
                        row.posted_at,
                        credit=row.credit - Decimal("0.01"),
                        user=row.user,
                    )
                )
            else:
                out.append(row)
        elif name == "round_amount":
            # One value for both sides of the entry, taken from the entry id so it
            # cannot differ between the debit line and the credit line.
            value = Decimal((int(entry_id.split("-")[1]) % 19 + 1) * 1000)
            out.append(
                Entry(
                    row.entry_id,
                    row.account,
                    row.entry_date,
                    row.posted_at,
                    debit=value if row.debit else Decimal("0"),
                    credit=value if row.credit else Decimal("0"),
                    user=row.user,
                )
            )
        elif name == "weekend_posting":
            friday = date(2026, 3, 6) + timedelta(days=7 * generator.randrange(0, 3))
            out.append(
                Entry(
                    row.entry_id,
                    row.account,
                    friday,
                    datetime(friday.year, friday.month, friday.day, 10, 0, tzinfo=UTC),
                    debit=row.debit,
                    credit=row.credit,
                    user=row.user,
                )
            )
        elif name == "backdated":
            late = datetime.combine(
                row.entry_date + timedelta(days=12), datetime.min.time(), tzinfo=UTC
            )
            out.append(
                Entry(
                    row.entry_id,
                    row.account,
                    row.entry_date,
                    late.replace(hour=10),
                    debit=row.debit,
                    credit=row.credit,
                    user=row.user,
                )
            )
        else:
            out.append(row)
    return out


def build_from_config(
    config: object, *, seed: int = 20260302, entries: int = 600
) -> GeneratedLedger:
    """Build the ledger with the rates from a settings file."""
    rates = getattr(config, "fraud_rates", None)
    if not isinstance(rates, dict):
        raise TypeError("config must expose fraud_rates")
    return build_ledger(seed=seed, entries=entries, rates=rates)


def detection(ledger: GeneratedLedger) -> dict[str, object]:
    """Run the detectors and measure the hit rate for each planted type."""
    report = run_journal_tests(list(ledger.entries), rare_minimum=0)
    flagged: dict[str, set[str]] = {
        "unbalanced": {item.entry_id for item in report.findings if item.code == "unbalanced"},
        "round_amount": {item.entry_id for item in report.findings if item.code == "round_amount"},
        "weekend_posting": {
            item.entry_id for item in report.findings if item.code == "weekend_posting"
        },
        "backdated": {item.entry_id for item in report.findings if item.code == "backdated"},
    }
    indicators = related_party_indicators(list(ledger.vendors), list(ledger.people))
    flagged["related_party"] = {indicator.person_id for indicator in indicators}
    rows = []
    for name, planted in ledger.truth.items():
        found = flagged.get(name, set())
        rows.append(
            {
                "type": name,
                "rate": ledger.rates.get(name, 0.0),
                "planted": len(planted),
                "detected": len(planted & found),
                "detection_rate": (len(planted & found) / len(planted)) if planted else 0.0,
                "false_positives": len(found - planted),
            }
        )
    return {"spec": ledger.spec(), "rows": rows}
