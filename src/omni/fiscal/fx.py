"""Multi-currency conversion on a dated rate table.

A rate is a fact with a date and a source, so the table stores one rate per
currency pair per day and refuses to convert on a day it has no rate for. The
conversion is Decimal throughout, the rate that was used is returned with the
result, and a conversion that goes through the base currency says so.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any

from omni.fiscal.money import ZERO, as_decimal, round_by_law

__all__ = ["FxError", "Rate", "RateTable", "convert"]


class FxError(ValueError):
    """Raised when a conversion cannot be made from the table."""


@dataclass(frozen=True)
class Rate:
    """One quoted rate: how many units of ``quote`` one ``base`` buys."""

    day: date
    base: str
    quote: str
    rate: Decimal
    source: str = ""

    def to_dict(self) -> dict[str, Any]:
        """Canonical, JSON-safe form."""
        return {
            "date": self.day.isoformat(),
            "base": self.base,
            "quote": self.quote,
            "rate": str(self.rate),
            "source": self.source,
        }


class RateTable:
    """Rates keyed by day and currency pair, with no interpolation."""

    def __init__(self, rates: Iterable[Rate], *, base_currency: str = "EGP") -> None:
        """Store the rates, refusing two different rates for one day and pair."""
        self.base_currency = base_currency
        self._rates: dict[tuple[date, str, str], Rate] = {}
        for rate in rates:
            if rate.rate <= ZERO:
                raise FxError(f"rate {rate.base}/{rate.quote} on {rate.day} is not positive")
            key = (rate.day, rate.base, rate.quote)
            if key in self._rates and self._rates[key].rate != rate.rate:
                raise FxError(f"two rates for {rate.base}/{rate.quote} on {rate.day}")
            self._rates[key] = rate

    def get(self, day: date, base: str, quote: str) -> Rate:
        """The rate for exactly ``day``, or an error naming what is missing."""
        direct = self._rates.get((day, base, quote))
        if direct is not None:
            return direct
        inverse = self._rates.get((day, quote, base))
        if inverse is not None:
            return Rate(
                day=day,
                base=base,
                quote=quote,
                rate=Decimal(1) / inverse.rate,
                source=inverse.source,
            )
        raise FxError(f"no rate for {base}/{quote} on {day.isoformat()}")

    def convert(
        self,
        amount: str | Decimal,
        *,
        day: date,
        source: str,
        target: str,
        places: int = 2,
        law: str = "half_up",
    ) -> tuple[Decimal, Rate, str]:
        """Convert ``amount`` from ``source`` to ``target`` on ``day``.

        Returns the converted amount, the rate used, and the route taken:
        ``direct`` when the table quotes the pair, ``inverse`` when it quotes
        the opposite one, and ``via:<currency>`` when two rates were chained.
        """
        value = as_decimal(amount, field="amount")
        if source == target:
            return (
                value,
                Rate(day=day, base=source, quote=target, rate=Decimal(1), source="same currency"),
                "same",
            )
        try:
            rate = self.get(day, source, target)
        except FxError:
            first = self.get(day, source, self.base_currency)
            second = self.get(day, self.base_currency, target)
            chained = Rate(
                day=day,
                base=source,
                quote=target,
                rate=first.rate * second.rate,
                source=f"{first.source}; {second.source}",
            )
            converted = round_by_law(value * chained.rate, law, places=places)
            return converted, chained, f"via:{self.base_currency}"
        converted = round_by_law(value * rate.rate, law, places=places)
        route = "direct" if (day, source, target) in self._rates else "inverse"
        return converted, rate, route


def convert(
    amount: str | Decimal,
    *,
    table: RateTable,
    day: date,
    source: str,
    target: str,
    places: int = 2,
    law: str = "half_up",
) -> dict[str, Any]:
    """Convert and return a JSON-safe record of the conversion."""
    value, rate, route = table.convert(
        amount, day=day, source=source, target=target, places=places, law=law
    )
    return {
        "amount": str(as_decimal(amount, field="amount")),
        "source": source,
        "target": target,
        "date": day.isoformat(),
        "rate": str(rate.rate),
        "rate_source": rate.source,
        "route": route,
        "converted": str(value),
    }
