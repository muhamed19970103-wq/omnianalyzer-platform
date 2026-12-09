"""Aging: how old the unpaid balance is, as of a stated date.

The buckets are boundaries in days, declared by the caller, because an aging
schedule for a supplier ledger and one for receivables do not use the same cuts.
Every total is a ``Decimal``, and an entry dated after the as-of date is reported
as a negative age rather than silently dropped.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any

#: The usual cuts in days: current, then 30, 60, 90, and beyond.
DEFAULT_BOUNDS = (30, 60, 90)


@dataclass(frozen=True, slots=True)
class OpenItem:
    """One unpaid document."""

    party: str
    document: str
    document_date: date
    amount: Decimal


@dataclass(frozen=True, slots=True)
class AgingReport:
    """Bucket totals overall and per party, with the age of each item."""

    as_of: date
    bounds: tuple[int, ...]
    buckets: dict[str, Decimal] = field(default_factory=dict)
    by_party: dict[str, dict[str, Decimal]] = field(default_factory=dict)
    items: tuple[tuple[str, str, int, str], ...] = ()
    future_dated: int = 0

    def to_dict(self) -> dict[str, Any]:
        """A JSON-ready view."""
        return {
            "as_of": self.as_of.isoformat(),
            "bounds": list(self.bounds),
            "buckets": {name: format(value, "f") for name, value in self.buckets.items()},
            "by_party": {
                party: {name: format(value, "f") for name, value in row.items()}
                for party, row in self.by_party.items()
            },
            "items": [
                {"party": party, "document": document, "days": days, "bucket": bucket}
                for party, document, days, bucket in self.items
            ],
            "future_dated": self.future_dated,
        }


def _decimal(value: Any) -> Decimal:
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        return Decimal("0")


def bucket_name(days: int, bounds: tuple[int, ...]) -> str:
    """The bucket label for an age in days."""
    if days < 0:
        return "future"
    previous = 0
    for bound in bounds:
        if days < bound:
            return f"{previous}-{bound}"
        previous = bound
    return f"{previous}+"


def age(
    items: list[OpenItem], *, as_of: date, bounds: tuple[int, ...] = DEFAULT_BOUNDS
) -> AgingReport:
    """Age the open items as of a date."""
    if list(bounds) != sorted(bounds) or len(set(bounds)) != len(bounds):
        raise ValueError("bounds must be strictly increasing")
    labels = ["future"] + [bucket_name(bound - 1, bounds) for bound in [*bounds, bounds[-1] + 1]]
    totals = {label: Decimal("0") for label in labels}
    per_party: dict[str, dict[str, Decimal]] = {}
    rows = []
    future = 0
    for item in items:
        days = (as_of - item.document_date).days
        label = bucket_name(days, bounds)
        amount = _decimal(item.amount)
        totals[label] = totals.get(label, Decimal("0")) + amount
        row = per_party.setdefault(item.party, {key: Decimal("0") for key in labels})
        row[label] = row.get(label, Decimal("0")) + amount
        rows.append((item.party, item.document, days, label))
        if days < 0:
            future += 1
    return AgingReport(
        as_of=as_of,
        bounds=tuple(bounds),
        buckets=totals,
        by_party=per_party,
        items=tuple(rows),
        future_dated=future,
    )
