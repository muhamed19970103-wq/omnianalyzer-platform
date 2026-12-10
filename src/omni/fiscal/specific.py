"""VAT items taxed as a fixed amount per unit, not as a percentage.

Egyptian VAT has two shapes in the goods and services schedule: a percentage of
the value, and a fixed amount per unit of measure. Natural gas, for one, is
twenty pounds per thousand cubic feet. A tool that only understands percentages
returns zero for such an item while looking like it computed something, which is
worse than refusing: so this module refuses by name whenever it cannot charge an
item, and a percentage can never be applied to a specific-rated item.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any

from omni.fiscal.money import ZERO, as_decimal, round_by_law
from omni.fiscal.settings import MoneySettings

__all__ = [
    "SpecificError",
    "SpecificRate",
    "charge",
    "load_repealed_rows",
    "load_specific_rates",
    "vat_on",
]


class SpecificError(ValueError):
    """Raised when a specific-amount item cannot be charged as asked."""


@dataclass(frozen=True)
class SpecificRate:
    """One schedule item charged a fixed amount per unit."""

    kind: str
    item_ar: str
    amount: Decimal
    currency: str
    unit_ar: str
    source_id: str
    citation: str
    verified: bool = False
    effective_from: date | None = None
    effective_to: date | None = None

    def to_dict(self) -> dict[str, Any]:
        """Canonical, JSON-safe form."""
        return {
            "kind": self.kind,
            "item_ar": self.item_ar,
            "amount": str(self.amount),
            "currency": self.currency,
            "unit_ar": self.unit_ar,
            "source_id": self.source_id,
            "citation": self.citation,
            "verified": self.verified,
            "effective_from": self.effective_from.isoformat() if self.effective_from else None,
            "effective_to": self.effective_to.isoformat() if self.effective_to else None,
        }


def _date(entry: Mapping[str, Any], key: str, label: str) -> date | None:
    raw = entry.get(key)
    if raw is None:
        return None
    try:
        return date.fromisoformat(str(raw))
    except ValueError as exc:
        raise SpecificError(f"{label} has an unreadable {key} date {raw!r}") from exc


def load_specific_rates(raw: Iterable[Mapping[str, Any]]) -> dict[str, SpecificRate]:
    """Read specific-amount items keyed by kind, refusing an item that cannot be charged.

    An item with no unit of measure, no citation, no source, or an amount that is
    not positive is refused here rather than at charge time: a rate nobody can
    apply is a data defect, not a missing argument.
    """
    items: dict[str, SpecificRate] = {}
    for index, entry in enumerate(raw):
        kind = str(entry.get("kind") or "").strip()
        if not kind:
            raise SpecificError(f"specific item {index} has no kind")
        if kind in items:
            raise SpecificError(f"duplicate specific kind {kind!r}")
        unit = str(entry.get("unit_ar") or "").strip()
        if not unit:
            raise SpecificError(f"{kind} has no unit_ar; a fixed amount per what?")
        citation = str(entry.get("citation") or "").strip()
        if not citation:
            raise SpecificError(f"{kind} has no citation")
        source_id = str(entry.get("source_id") or "").strip()
        if not source_id:
            raise SpecificError(f"{kind} has no source_id")
        amount = as_decimal(entry.get("amount"), field=f"{kind}.amount")
        if amount <= ZERO:
            raise SpecificError(f"{kind} amount {amount} is not positive")
        start = _date(entry, "from", kind)
        end = _date(entry, "to", kind)
        if start is not None and end is not None and end < start:
            raise SpecificError(f"{kind} ends {end} before it starts {start}")
        items[kind] = SpecificRate(
            kind=kind,
            item_ar=str(entry.get("item_ar") or kind),
            amount=amount,
            currency=str(entry.get("currency") or "EGP"),
            unit_ar=unit,
            source_id=source_id,
            citation=citation,
            verified=bool(entry.get("verified", False)),
            effective_from=start,
            effective_to=end,
        )
    return items


def load_repealed_rows(raw: Iterable[Mapping[str, Any]]) -> dict[str, dict[str, Any]]:
    """Read the schedule rows a law struck out, keyed by row number.

    A repealed row is kept so a caller asking about it gets "repealed by article
    so-and-so" instead of silently falling through to the general rate.
    """
    rows: dict[str, dict[str, Any]] = {}
    for entry in raw:
        row = str(entry.get("row") or "").strip()
        if not row:
            raise SpecificError("a repealed row entry has no row number")
        if not str(entry.get("citation") or "").strip():
            raise SpecificError(f"repealed row {row} has no citation")
        if not str(entry.get("source_id") or "").strip():
            raise SpecificError(f"repealed row {row} has no source_id")
        rows[row] = dict(entry)
    return rows


def charge(
    quantity: Any,
    rate: SpecificRate,
    *,
    on: date | None = None,
    settings: MoneySettings | None = None,
) -> Decimal:
    """The fixed amount due on ``quantity`` units of ``rate``'s item."""
    if on is not None:
        if rate.effective_from and on < rate.effective_from:
            raise SpecificError(
                f"{rate.kind} is not in force on {on}; the item starts {rate.effective_from}"
            )
        if rate.effective_to and on > rate.effective_to:
            raise SpecificError(
                f"{rate.kind} is not in force on {on}; the item ended {rate.effective_to}"
            )
    units = as_decimal(quantity, field="quantity")
    if units < ZERO:
        raise SpecificError("a negative quantity cannot be charged")
    cfg = settings or MoneySettings()
    return round_by_law(units * rate.amount, cfg.law, places=cfg.places)


def vat_on(
    kind: str,
    *,
    specific_rates: Mapping[str, SpecificRate],
    percentage_rate: Decimal | None = None,
    amount: Any = None,
    quantity: Any = None,
    on: date | None = None,
    settings: MoneySettings | None = None,
) -> Decimal:
    """VAT due on one item, whether it is a percentage or a fixed amount per unit.

    A specific-rated item can only be charged per unit: asking for a percentage on
    it is refused by name instead of returning the general rate. An item the
    caller has no shape for is refused with the specific kinds that are known.
    """
    if kind in specific_rates:
        rate = specific_rates[kind]
        if amount is not None:
            raise SpecificError(
                f"{kind} is charged a fixed {rate.amount} {rate.currency} per {rate.unit_ar}; "
                "a percentage of the value cannot be applied to it"
            )
        if quantity is None:
            raise SpecificError(f"{kind} needs a quantity in {rate.unit_ar}, not an amount")
        return charge(quantity, rate, on=on, settings=settings)
    if percentage_rate is None:
        known = ", ".join(sorted(specific_rates)) or "none"
        raise SpecificError(
            f"{kind} is neither a percentage rate this call declares nor a specific-amount "
            f"item; specific items known: {known}"
        )
    if quantity is not None:
        raise SpecificError(f"{kind} is charged a percentage of the value, not per unit")
    if amount is None:
        raise SpecificError(f"{kind} needs an amount to take a percentage of")
    cfg = settings or MoneySettings()
    return round_by_law(
        as_decimal(amount, field="amount") * percentage_rate, cfg.law, places=cfg.places
    )
