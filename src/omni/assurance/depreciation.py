"""Depreciation checks: recompute every asset's charge instead of trusting the register.

At every period end an accountant walks the fixed-asset register and re-derives the charge for
each asset. It is mechanical, it is where a wrong register stays wrong for months, and it is
exactly the work this module removes: give it the register and the period end, and it returns
the assets whose booked charge disagrees with the recomputed one, the assets depreciated past
their cost, the assets past the end of their life still being charged, and the ones with no
charge at all.

Money is ``Decimal`` throughout. A straight-line schedule puts the rounding residue in the last
period, so the schedule adds up to ``cost - salvage`` exactly and never to a piastre more.

Policy, stated rather than assumed: the acquisition month is month zero, so depreciation starts
the month after acquisition. ``months_elapsed`` counts whole months from the acquisition date to
the period end on that basis.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Final

from omni.core.exceptions import OmniError

#: Two places, because a piastre is the smallest unit a register holds.
PIECE: Final[Decimal] = Decimal("0.01")

#: The methods this module can recompute.
STRAIGHT_LINE: Final[str] = "straight_line"
DECLINING_BALANCE: Final[str] = "declining_balance"


def _money(value: Any, *, field: str) -> Decimal:
    """Read an amount as ``Decimal``, refusing anything that is not one."""
    try:
        return Decimal(str(value))
    except (ArithmeticError, ValueError) as error:
        raise OmniError(
            f"{field} is not an amount: {value!r}",
            code="OMNI-ASS-001",
            context={"field": field, "value": str(value)},
        ) from error


def _round(value: Decimal) -> Decimal:
    return value.quantize(PIECE, rounding=ROUND_HALF_UP)


@dataclass(frozen=True, slots=True)
class Asset:
    """One line of the fixed-asset register, as the accountant keeps it."""

    asset_id: str
    cost: Decimal
    useful_life_months: int
    acquired_on: date
    salvage: Decimal = Decimal("0")
    method: str = STRAIGHT_LINE
    rate: Decimal | None = None
    accumulated: Decimal = Decimal("0")
    booked_charge: Decimal = Decimal("0")


@dataclass(frozen=True, slots=True)
class DepreciationFinding:
    """One asset whose numbers do not agree with the recomputed schedule."""

    asset_id: str
    rule_id: str
    severity: str
    title_ar: str
    detail_ar: str
    expected: Decimal | None = None
    booked: Decimal | None = None
    difference: Decimal | None = None

    def to_dict(self) -> dict[str, Any]:
        """A JSON-ready view."""
        return {
            "asset_id": self.asset_id,
            "rule_id": self.rule_id,
            "severity": self.severity,
            "title_ar": self.title_ar,
            "detail_ar": self.detail_ar,
            "expected": None if self.expected is None else str(self.expected),
            "booked": None if self.booked is None else str(self.booked),
            "difference": None if self.difference is None else str(self.difference),
        }


@dataclass(frozen=True, slots=True)
class DepreciationReport:
    """What the check found across the register."""

    findings: tuple[DepreciationFinding, ...]
    checked: int
    months_elapsed: dict[str, int]
    total_difference: Decimal

    @property
    def clean(self) -> bool:
        """Whether the register agrees with the recomputed schedule."""
        return not self.findings

    def to_dict(self) -> dict[str, Any]:
        """A JSON-ready view."""
        return {
            "checked": self.checked,
            "clean": self.clean,
            "total_difference": str(self.total_difference),
            "findings": [finding.to_dict() for finding in self.findings],
        }


def months_elapsed(asset: Asset, period_end: date) -> int:
    """Whole months from the acquisition month to the period end, acquisition month zero."""
    months = (period_end.year - asset.acquired_on.year) * 12 + (
        period_end.month - asset.acquired_on.month
    )
    return max(months, 0)


def straight_line_charge(asset: Asset) -> Decimal:
    """The monthly straight-line charge, rounded to the piastre."""
    if asset.useful_life_months <= 0:
        raise OmniError(
            "useful life must be at least one month",
            code="OMNI-ASS-002",
            context={"asset_id": asset.asset_id, "useful_life_months": asset.useful_life_months},
        )
    base = asset.cost - asset.salvage
    if base <= 0:
        return Decimal("0.00")
    return _round(base / asset.useful_life_months)


def schedule(asset: Asset) -> tuple[Decimal, ...]:
    """The full straight-line schedule, with the rounding residue in the last period."""
    if asset.useful_life_months <= 0:
        raise OmniError(
            "useful life must be at least one month",
            code="OMNI-ASS-002",
            context={"asset_id": asset.asset_id, "useful_life_months": asset.useful_life_months},
        )
    base = asset.cost - asset.salvage
    if base <= 0:
        return tuple(Decimal("0.00") for _ in range(asset.useful_life_months))
    monthly = _round(base / asset.useful_life_months)
    periods = [monthly] * (asset.useful_life_months - 1)
    periods.append(_round(base - monthly * (asset.useful_life_months - 1)))
    return tuple(periods)


def expected_charge(asset: Asset, period_end: date) -> Decimal:
    """What this period's charge should be under the asset's own method."""
    elapsed = months_elapsed(asset, period_end)
    if elapsed <= 0 or elapsed > asset.useful_life_months:
        return Decimal("0.00")
    if asset.method == DECLINING_BALANCE:
        if asset.rate is None:
            raise OmniError(
                "a declining-balance asset needs a monthly rate",
                code="OMNI-ASS-003",
                context={"asset_id": asset.asset_id},
            )
        base = asset.cost - asset.accumulated
        if base <= 0:
            return Decimal("0.00")
        charge = _round(base * asset.rate)
        return min(charge, _round(base))
    if asset.method != STRAIGHT_LINE:
        raise OmniError(
            f"unknown depreciation method: {asset.method!r}",
            code="OMNI-ASS-004",
            context={"asset_id": asset.asset_id, "method": asset.method},
        )
    if elapsed == asset.useful_life_months:
        return schedule(asset)[-1]
    return straight_line_charge(asset)


def check_depreciation(
    assets: list[Asset],
    *,
    period_end: date,
    tolerance: Decimal = PIECE,
) -> DepreciationReport:
    """Recompute every asset's charge and report the ones that disagree."""
    findings: list[DepreciationFinding] = []
    elapsed_by_asset: dict[str, int] = {}
    total = Decimal("0.00")

    for asset in assets:
        elapsed = months_elapsed(asset, period_end)
        elapsed_by_asset[asset.asset_id] = elapsed
        cost = _money(asset.cost, field="cost")
        salvage = _money(asset.salvage, field="salvage")
        accumulated = _money(asset.accumulated, field="accumulated")
        booked = _money(asset.booked_charge, field="booked_charge")
        expected = expected_charge(asset, period_end)

        if booked < 0:
            findings.append(
                DepreciationFinding(
                    asset_id=asset.asset_id,
                    rule_id="DEPRECIATION_NEGATIVE_CHARGE",
                    severity="خطأ",
                    title_ar="إهلاك سالب",
                    detail_ar=(
                        f"الأصل {asset.asset_id}: الإهلاك المسجّل {booked} سالب. "
                        "الإهلاك مايصحّش يكون بالسالب."
                    ),
                    expected=expected,
                    booked=booked,
                    difference=booked,
                )
            )
            continue

        ceiling = _round(cost - salvage)
        if accumulated + booked > ceiling + tolerance:
            over = _round(accumulated + booked - ceiling)
            findings.append(
                DepreciationFinding(
                    asset_id=asset.asset_id,
                    rule_id="DEPRECIATION_OVER_COST",
                    severity="خطأ",
                    title_ar="إهلاك أكبر من التكلفة",
                    detail_ar=(
                        f"الأصل {asset.asset_id}: المتراكم {accumulated} + الشهر {booked} "
                        f"يتجاوز القابل للإهلاك {ceiling} بمقدار {over}."
                    ),
                    expected=ceiling,
                    booked=_round(accumulated + booked),
                    difference=over,
                )
            )
            continue

        if elapsed > asset.useful_life_months and booked > 0:
            findings.append(
                DepreciationFinding(
                    asset_id=asset.asset_id,
                    rule_id="DEPRECIATION_PAST_LIFE",
                    severity="تحذير",
                    title_ar="إهلاك بعد نهاية العمر",
                    detail_ar=(
                        f"الأصل {asset.asset_id}: العمر {asset.useful_life_months} شهر "
                        f"واتمرّ عليه {elapsed} شهر، ولسه بيتحمّل {booked}."
                    ),
                    expected=Decimal("0.00"),
                    booked=booked,
                    difference=booked,
                )
            )
            continue

        if 0 < elapsed <= asset.useful_life_months and booked == 0 and expected > 0:
            findings.append(
                DepreciationFinding(
                    asset_id=asset.asset_id,
                    rule_id="DEPRECIATION_MISSING_CHARGE",
                    severity="تحذير",
                    title_ar="إهلاك ناقص",
                    detail_ar=(
                        f"الأصل {asset.asset_id}: المفروض {expected} الشهر ده ومفيش إهلاك مسجّل."
                    ),
                    expected=expected,
                    booked=Decimal("0.00"),
                    difference=expected,
                )
            )
            continue

        difference = _round(booked - expected)
        if abs(difference) > tolerance:
            total += abs(difference)
            findings.append(
                DepreciationFinding(
                    asset_id=asset.asset_id,
                    rule_id="DEPRECIATION_SCHEDULE_MISMATCH",
                    severity="تحذير",
                    title_ar="إهلاك مخالف للجدول",
                    detail_ar=(
                        f"الأصل {asset.asset_id}: المسجّل {booked} والمحسوب {expected}، "
                        f"والفرق {difference}."
                    ),
                    expected=expected,
                    booked=booked,
                    difference=difference,
                )
            )

    return DepreciationReport(
        findings=tuple(findings),
        checked=len(assets),
        months_elapsed=elapsed_by_asset,
        total_difference=_round(total),
    )
