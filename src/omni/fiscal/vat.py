"""Three-way VAT reconciliation: ledgers against returns against invoices.

Three sources are read per period: what the books say the tax was, what the
filed return says, and what the invoices themselves say. Each period is
compared pairwise, and every pair that does not agree produces one mismatch
record carrying both totals and the exact difference. A period where all three
agree produces none.

Nothing is netted across periods: a shortfall in one month is never cancelled
by an excess in another, because a return is filed per period and so is the
question the tax authority asks.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from omni.fiscal.money import ZERO, as_decimal, round_by_law
from omni.fiscal.settings import MoneySettings

__all__ = [
    "Mismatch",
    "PeriodResult",
    "ThreeWayVat",
    "VatDoc",
    "reconcile_three_way",
]

LEDGER = "دفاتر"
RETURN = "إقرار"
INVOICES = "فواتير"
PAIRS = ((LEDGER, RETURN), (LEDGER, INVOICES), (RETURN, INVOICES))


@dataclass(frozen=True)
class VatDoc:
    """One source's tax figures for one period."""

    period: str
    net: Decimal
    vat: Decimal
    count: int = 1

    def to_dict(self) -> dict[str, Any]:
        """Canonical, JSON-safe form."""
        return {
            "period": self.period,
            "net": str(self.net),
            "vat": str(self.vat),
            "count": self.count,
        }


@dataclass(frozen=True)
class Mismatch:
    """One pair that disagrees in one period."""

    index: int
    period: str
    left_source: str
    right_source: str
    left_vat: Decimal
    right_vat: Decimal
    difference: Decimal

    def to_dict(self) -> dict[str, Any]:
        """Canonical, JSON-safe form with the difference spelled out."""
        return {
            "index": self.index,
            "period": self.period,
            "pair": f"{self.left_source}/{self.right_source}",
            "left_vat": str(self.left_vat),
            "right_vat": str(self.right_vat),
            "difference": str(self.difference),
            "difference_abs": str(abs(self.difference)),
        }


@dataclass(frozen=True)
class PeriodResult:
    """One period with all three sources' totals."""

    period: str
    totals: Mapping[str, Decimal]
    counts: Mapping[str, int]
    agrees: bool

    def to_dict(self) -> dict[str, Any]:
        """Canonical, JSON-safe form."""
        return {
            "period": self.period,
            "totals": {key: str(value) for key, value in self.totals.items()},
            "counts": dict(self.counts),
            "agrees": self.agrees,
        }


@dataclass(frozen=True)
class ThreeWayVat:
    """The whole reconciliation: periods, mismatches, and totals per source."""

    periods: tuple[PeriodResult, ...]
    mismatches: tuple[Mismatch, ...]
    totals: Mapping[str, Decimal]
    rounding: Mapping[str, Any] | None = None

    @property
    def is_reconciled(self) -> bool:
        """True only when no pair disagrees in any period."""
        return not self.mismatches

    def to_dict(self) -> dict[str, Any]:
        """Canonical, JSON-safe form."""
        return {
            "periods": [item.to_dict() for item in self.periods],
            "period_count": len(self.periods),
            "mismatch_count": len(self.mismatches),
            "mismatches": [item.to_dict() for item in self.mismatches],
            "totals": {key: str(value) for key, value in self.totals.items()},
            "is_reconciled": self.is_reconciled,
            "rounding": dict(self.rounding) if self.rounding else None,
        }


def _bucket(docs: Iterable[VatDoc]) -> dict[str, tuple[Decimal, Decimal, int]]:
    out: dict[str, tuple[Decimal, Decimal, int]] = {}
    for doc in docs:
        net, vat, count = out.get(doc.period, (ZERO, ZERO, 0))
        out[doc.period] = (net + doc.net, vat + doc.vat, count + doc.count)
    return out


def reconcile_three_way(
    ledger: Sequence[VatDoc],
    filed: Sequence[VatDoc],
    invoices: Sequence[VatDoc],
    *,
    tolerance: str | Decimal = "0.00",
    settings: MoneySettings | None = None,
) -> ThreeWayVat:
    """Reconcile the three sources period by period.

    ``tolerance`` is an absolute amount; a pair inside it counts as agreeing,
    and the tolerance is applied the same way to every pair. A period present
    in one source and missing from another is a mismatch of the full amount,
    because a missing return is not the same as a return of zero.

    Every source total is rounded to the project's places under the project's
    law before the pairs are compared, and the rounding used is reported. The
    shipped default is two places and half up, so a figure that is already two
    places comes out exactly as it was; a project that keeps whole pounds or
    rounds by truncation gets its own law here instead of half up.
    """
    cfg = settings or MoneySettings()
    places = cfg.places
    tol = as_decimal(tolerance, field="tolerance")
    if tol < ZERO:
        raise ValueError("tolerance cannot be negative")
    if not (ledger or filed or invoices):
        raise ValueError("no documents to reconcile")

    buckets = {LEDGER: _bucket(ledger), RETURN: _bucket(filed), INVOICES: _bucket(invoices)}
    periods = sorted({period for bucket in buckets.values() for period in bucket})

    period_results: list[PeriodResult] = []
    mismatches: list[Mismatch] = []
    for period in periods:
        totals = {
            name: round_by_law(
                buckets[name].get(period, (ZERO, ZERO, 0))[1], cfg.law, places=places
            )
            for name in buckets
        }
        counts = {name: buckets[name].get(period, (ZERO, ZERO, 0))[2] for name in buckets}
        agrees = True
        for left, right in PAIRS:
            difference = totals[left] - totals[right]
            if abs(difference) <= tol:
                continue
            agrees = False
            mismatches.append(
                Mismatch(
                    index=len(mismatches) + 1,
                    period=period,
                    left_source=left,
                    right_source=right,
                    left_vat=totals[left],
                    right_vat=totals[right],
                    difference=difference,
                )
            )
        period_results.append(
            PeriodResult(period=period, totals=totals, counts=counts, agrees=agrees)
        )

    # The grand total is the sum of the period totals, not a fresh rounding of the
    # unrounded sum: the two answers differ by a piastre (420.01 against 420.00)
    # and then the report's own total disagrees with its own rows.
    grand = {
        name: round_by_law(
            sum((period.totals[name] for period in period_results), ZERO), cfg.law, places=places
        )
        for name in buckets
    }
    return ThreeWayVat(
        periods=tuple(period_results),
        mismatches=tuple(mismatches),
        totals=grand,
        rounding={"law": cfg.law, "places": places},
    )
