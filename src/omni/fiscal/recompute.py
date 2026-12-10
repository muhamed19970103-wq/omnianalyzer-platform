"""Recompute tax and split a difference into rounding and real difference.

A recorded tax figure can differ from the recomputed one for two reasons: the
filer rounded, or the filer is wrong. This module separates the two. It
computes the exact tax, applies a declared rounding law, and then classifies
the recorded figure against both:

* equal to the rounded figure: مطابق
* different from the rounded figure but equal to the exact one: فرق تقريب
* different from both, inside a declared tolerance: فرق تقريب داخل السماحية
* different from both, outside the tolerance: فرق حقيقي

The rounding part and the real part are reported as separate numbers, so a
report never adds them into one figure that hides which is which.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from omni.fiscal.money import ZERO, as_decimal, round_by_law
from omni.fiscal.settings import MoneySettings

__all__ = ["Recompute", "recompute_tax"]

MATCH = "مطابق"
ROUNDING_ONLY = "فرق تقريب"
ROUNDING_WITHIN_TOLERANCE = "فرق تقريب داخل السماحية"
REAL_DIFFERENCE = "فرق حقيقي"


@dataclass(frozen=True)
class Recompute:
    """One recomputed tax figure with its difference split in two."""

    net: Decimal
    rate: Decimal
    exact: Decimal
    rounded: Decimal
    recorded: Decimal
    law: str
    places: int
    rounding_part: Decimal
    real_part: Decimal
    verdict: str

    @property
    def total_difference(self) -> Decimal:
        """Recorded minus the rounded figure, the whole gap."""
        return self.recorded - self.rounded

    def to_dict(self) -> dict[str, Any]:
        """Canonical, JSON-safe form, every amount a string."""
        return {
            "net": str(self.net),
            "rate": str(self.rate),
            "exact": str(self.exact),
            "rounded": str(self.rounded),
            "recorded": str(self.recorded),
            "rounding_law": self.law,
            "places": self.places,
            "rounding_part": str(self.rounding_part),
            "real_part": str(self.real_part),
            "total_difference": str(self.total_difference),
            "verdict": self.verdict,
        }


def recompute_tax(
    net: str | Decimal,
    rate: str | Decimal,
    recorded: str | Decimal,
    *,
    law: str | None = None,
    places: int | None = None,
    tolerance: str | Decimal = "0.00",
    settings: MoneySettings | None = None,
) -> Recompute:
    """Recompute tax on ``net`` at ``rate`` and classify ``recorded``.

    ``exact`` is the unrounded product, ``rounded`` is ``exact`` under ``law``,
    ``rounding_part`` is ``rounded - exact`` (the part the law explains) and
    ``real_part`` is ``recorded - rounded`` (the part nothing explains).

    The law and the places come from ``settings`` when the caller does not name
    them: a project that keeps its books in whole pounds and rounds by
    truncation must not be told its rounding difference under banker's rounding.
    An explicit ``law`` or ``places`` still wins, so existing callers are
    unchanged.
    """
    cfg = settings or MoneySettings()
    chosen_law = law if law is not None else cfg.law
    chosen_places = places if places is not None else cfg.places
    net_value = as_decimal(net, field="net")
    rate_value = as_decimal(rate, field="rate")
    recorded_value = as_decimal(recorded, field="recorded")
    tol = as_decimal(tolerance, field="tolerance")
    if tol < ZERO:
        raise ValueError("tolerance cannot be negative")
    if not (Decimal("0") <= rate_value <= Decimal("1")):
        raise ValueError(f"rate {rate_value} is outside 0 to 1")

    exact = net_value * rate_value
    rounded = round_by_law(exact, chosen_law, places=chosen_places)
    rounding_part = rounded - exact
    real_part = recorded_value - rounded

    if recorded_value == rounded:
        verdict = MATCH
    elif recorded_value == exact:
        verdict = ROUNDING_ONLY
    elif abs(real_part) <= tol:
        verdict = ROUNDING_WITHIN_TOLERANCE
    else:
        verdict = REAL_DIFFERENCE

    return Recompute(
        net=net_value,
        rate=rate_value,
        exact=exact,
        rounded=rounded,
        recorded=recorded_value,
        law=chosen_law,
        places=chosen_places,
        rounding_part=rounding_part,
        real_part=real_part,
        verdict=verdict,
    )
