"""Cohorts: group by the period of a customer's first event, then count returns.

A cohort is the set of customers whose first event falls in one period. Each
later period counts how many of that cohort were active, and the rate divides
by the cohort's own size, so a small cohort cannot look strong by arithmetic.
Period indexes are counted from the cohort's first period, never from the
calendar, which is what makes an average across cohorts meaningful.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

__all__ = ["CohortError", "RetentionMatrix", "RetentionRow", "build", "period_key"]

PERIODS: tuple[str, ...] = ("month", "quarter", "year")


class CohortError(ValueError):
    """A cohort table could not be built from the events given."""


def _index(ts: datetime, period: str) -> int:
    """A period's ordinal, so two dates can be compared by period."""
    if period == "month":
        return ts.year * 12 + (ts.month - 1)
    if period == "quarter":
        return ts.year * 4 + (ts.month - 1) // 3
    if period == "year":
        return ts.year
    raise CohortError(f"period must be one of {PERIODS}, not {period!r}")


def period_key(ts: datetime, period: str = "month") -> str:
    """The label of the period a timestamp falls in."""
    if period == "month":
        return f"{ts.year:04d}-{ts.month:02d}"
    if period == "quarter":
        return f"{ts.year:04d}-Q{(ts.month - 1) // 3 + 1}"
    if period == "year":
        return f"{ts.year:04d}"
    raise CohortError(f"period must be one of {PERIODS}, not {period!r}")


@dataclass(frozen=True)
class RetentionRow:
    """One cohort and how much of it came back in each period since."""

    cohort: str
    size: int
    active: tuple[int, ...]
    rates: tuple[Decimal | None, ...]

    def to_dict(self) -> dict[str, Any]:
        """Canonical, JSON-safe form."""
        return {
            "cohort": self.cohort,
            "size": self.size,
            "active": list(self.active),
            "rates": [None if rate is None else str(rate) for rate in self.rates],
        }


@dataclass(frozen=True)
class RetentionMatrix:
    """Every cohort, plus the average rate at each period index."""

    period: str
    periods: int
    rows: tuple[RetentionRow, ...]
    average: tuple[Decimal | None, ...]

    def to_dict(self) -> dict[str, Any]:
        """Canonical, JSON-safe form."""
        return {
            "period": self.period,
            "periods": self.periods,
            "rows": [row.to_dict() for row in self.rows],
            "average": [None if rate is None else str(rate) for rate in self.average],
        }


def build(  # noqa: PLR0912 - one branch per declared period rule
    events: Iterable[Mapping[str, Any]],
    *,
    period: str = "month",
    periods: int = 6,
    places: int = 4,
) -> RetentionMatrix:
    """Build the matrix from events of ``customer`` and ``ts``.

    A customer joins the cohort of their earliest event. A period index counts
    from the cohort's first period; an index past the last event is None
    because the period has not happened yet, and a zero would read as total
    churn.
    """
    if period not in PERIODS:
        raise CohortError(f"period must be one of {PERIODS}, not {period!r}")
    if periods < 1:
        raise CohortError("periods must be at least 1")
    seen: dict[str, dict[int, set[str]]] = {}
    first: dict[str, int] = {}
    last = 0
    for event in events:
        try:
            customer = str(event["customer"])
            ts = event["ts"]
        except KeyError as exc:
            raise CohortError(f"event is missing {exc.args[0]!r}") from exc
        if not isinstance(ts, datetime):
            raise CohortError(f"ts for {customer!r} is not a datetime")
        index = _index(ts, period)
        last = max(last, index)
        if customer not in first or index < first[customer]:
            first[customer] = index
        seen.setdefault(customer, {}).setdefault(index, set()).add(customer)
    if not seen:
        raise CohortError("no events to build cohorts from")
    quantum = Decimal(1).scaleb(-places)
    sizes: dict[int, int] = {}
    for index in first.values():
        sizes[index] = sizes.get(index, 0) + 1
    rows: list[RetentionRow] = []
    for start in sorted(sizes):
        members = {name for name, index in first.items() if index == start}
        active: list[int] = []
        rates: list[Decimal | None] = []
        for offset in range(periods):
            index = start + offset
            if index > last:
                active.append(0)
                rates.append(None)
                continue
            count = sum(1 for name in members if index in seen.get(name, {}))
            active.append(count)
            rate = (Decimal(count) / Decimal(len(members))).quantize(
                quantum, rounding=ROUND_HALF_UP
            )
            rates.append(rate)
        rows.append(
            RetentionRow(
                cohort=period_key(_from_index(start, period), period),
                size=len(members),
                active=tuple(active),
                rates=tuple(rates),
            )
        )
    average: list[Decimal | None] = []
    for offset in range(periods):
        values: list[Decimal] = []
        for row in rows:
            maybe = row.rates[offset]
            if maybe is not None:
                values.append(maybe)
        if not values:
            average.append(None)
            continue
        total = sum(values, Decimal("0"))
        average.append((total / Decimal(len(values))).quantize(quantum, rounding=ROUND_HALF_UP))
    return RetentionMatrix(period=period, periods=periods, rows=tuple(rows), average=tuple(average))


def _from_index(index: int, period: str) -> datetime:
    """Turn a period ordinal back into a date inside that period."""
    if period == "month":
        return datetime(index // 12, index % 12 + 1, 1)  # noqa: DTZ001 - a period label needs no zone
    if period == "quarter":
        return datetime(index // 4, (index % 4) * 3 + 1, 1)  # noqa: DTZ001 - a period label needs no zone
    return datetime(index, 1, 1)  # noqa: DTZ001 - a period label needs no zone
