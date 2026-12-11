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
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Final

from omni.core.exceptions import OmniError
from omni.format.numbers import percent_signs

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


def _rate(value: Any) -> Decimal:
    """A register rate as a fraction: «25%», «25» and «0.25» all mean a quarter."""
    text = str(value).strip().replace(",", "")
    for sign in percent_signs():
        text = text.replace(sign, "")
    rate = _money(text, field="rate")
    # A register writes the rate as a yearly percentage: «25%», «25» and «1» all
    # mean that many percent. The boundary used to be > 1, so a rate of exactly
    # «1» stayed a fraction and charged 120,000 x 1/12 = 10,000 a month instead of
    # 100. Anything at or above one whole unit is a percentage.
    return rate / 100 if rate >= 1 else rate


def _round(value: Decimal) -> Decimal:
    return value.quantize(PIECE, rounding=ROUND_HALF_UP)


#: What the register's headers may say, English and Arabic, for each field we need.
COLUMN_ALIASES: Final[dict[str, tuple[str, ...]]] = {
    "asset_id": ("asset_id", "asset", "id", "code", "كود الأصل", "الأصل", "كود"),
    "cost": ("cost", "historical_cost", "التكلفة", "تكلفة", "القيمة الدفترية"),
    "useful_life_months": (
        "useful_life_months",
        "life_months",
        "life",
        "العمر بالأشهر",
        "العمر",
        "عدد أشهر العمر",
    ),
    "acquired_on": ("acquired_on", "acquired", "purchase_date", "تاريخ الشراء", "تاريخ الاقتناء"),
    "salvage": ("salvage", "residual", "القيمة التخريدية", "قيمة تخريدية"),
    "method": ("method", "الطريقة", "طريقة الإهلاك"),
    "rate": ("rate", "annual_rate", "المعدل", "نسبة الإهلاك"),
    "accumulated": ("accumulated", "accumulated_depreciation", "مجمع الإهلاك"),
    "booked_charge": ("booked_charge", "charge", "depreciation", "إهلاك الشهر", "إهلاك الفترة"),
}

#: The fields a register cannot be read without.
REQUIRED_FIELDS: Final[tuple[str, ...]] = ("asset_id", "cost", "useful_life_months", "acquired_on")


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
    #: A fixed-asset register writes the rate as a yearly percentage («نسبة الإهلاك»
    #: 25%), and the schedule charges one month at a time. A rate built in code is
    #: monthly unless the caller says otherwise.
    rate_is_annual: bool = False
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


def _as_date(value: Any, *, field: str, asset_id: str) -> date:
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    if isinstance(value, datetime):
        return value.date()
    try:
        return date.fromisoformat(str(value).strip()[:10])
    except ValueError as error:
        raise OmniError(
            f"{field} is not a date: {value!r}",
            code="OMNI-ASS-007",
            context={"asset_id": asset_id, "field": field, "value": str(value)},
        ) from error


def _optional(row: dict[str, Any], name: str) -> Any:
    value = row.get(name)
    return None if value is None or value == "" else value


def register_from_table(table: Any) -> list[Asset]:
    """Read a fixed-asset register from an ingested spreadsheet table.

    Header names are matched in English and Arabic. A register missing one of the four fields
    the check cannot work without is refused with the headers that were found, rather than read
    as if the missing column were zero.
    """
    names = {str(name).strip().lower(): str(name) for name in table.column_names}

    def column(field: str) -> str | None:
        for alias in COLUMN_ALIASES[field]:
            if alias.lower() in names:
                return names[alias.lower()]
        return None

    resolved = {field: column(field) for field in COLUMN_ALIASES}
    missing = [field for field in REQUIRED_FIELDS if resolved[field] is None]
    if missing:
        raise OmniError(
            "the register is missing required columns: " + ", ".join(missing),
            code="OMNI-ASS-006",
            context={"missing": missing, "headers": list(names.values())},
        )

    def column_values(field: str) -> list[Any] | None:
        name = resolved[field]
        return None if name is None else list(table[name].to_pylist())

    required: dict[str, list[Any]] = {}
    for field in REQUIRED_FIELDS:
        values = column_values(field)
        assert values is not None  # checked above: the field resolved to a column  # noqa: S101
        required[field] = values
    optional = {
        field: column_values(field) for field in COLUMN_ALIASES if field not in REQUIRED_FIELDS
    }

    def cell(field: str, index: int) -> Any:
        values = optional[field]
        return None if values is None else values[index]

    assets: list[Asset] = []
    for index in range(table.num_rows):
        asset_id = str(required["asset_id"][index])
        cost = _money(required["cost"][index], field="cost")
        life = int(required["useful_life_months"][index])
        acquired = _as_date(required["acquired_on"][index], field="acquired_on", asset_id=asset_id)
        salvage_value = cell("salvage", index)
        method_value = cell("method", index)
        rate_value = cell("rate", index)
        accumulated_value = cell("accumulated", index)
        booked_value = cell("booked_charge", index)
        assets.append(
            Asset(
                asset_id=asset_id,
                cost=cost,
                useful_life_months=life,
                acquired_on=acquired,
                salvage=(
                    Decimal("0")
                    if salvage_value is None
                    else _money(salvage_value, field="salvage")
                ),
                method=STRAIGHT_LINE if method_value is None else str(method_value),
                rate=None if rate_value is None else _rate(rate_value),
                # The register column is a yearly percentage, and the schedule is
                # monthly. Reading it as monthly charged 120,000 at 25% thirty
                # thousand a month instead of two thousand five hundred.
                rate_is_annual=True,
                accumulated=(
                    Decimal("0")
                    if accumulated_value is None
                    else _money(accumulated_value, field="accumulated")
                ),
                booked_charge=(
                    Decimal("0")
                    if booked_value is None
                    else _money(booked_value, field="booked_charge")
                ),
            )
        )
    return assets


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


def monthly_rate(asset: Asset) -> Decimal:
    """The rate one month is charged at, from the rate the register holds."""
    if asset.rate is None:
        raise OmniError(
            "a declining-balance asset needs a rate",
            code="OMNI-ASS-003",
            context={"asset_id": asset.asset_id},
        )
    rate = asset.rate / 12 if asset.rate_is_annual else asset.rate
    if rate <= 0 or rate >= 1:
        raise OmniError(
            "a declining-balance rate must be between 0 and 1",
            code="OMNI-ASS-005",
            context={"asset_id": asset.asset_id, "rate": str(asset.rate)},
        )
    return rate


def declining_schedule(asset: Asset) -> tuple[Decimal, ...]:
    """The full declining-balance schedule, stopping when only the salvage value is left.

    The charge is the rate applied to the carrying amount, and the last period takes the rest
    so the schedule adds up to ``cost - salvage`` exactly.
    """
    rate = monthly_rate(asset)
    base = asset.cost - asset.salvage
    if base <= 0:
        return tuple(Decimal("0.00") for _ in range(asset.useful_life_months))
    periods: list[Decimal] = []
    carrying = asset.cost
    for _ in range(asset.useful_life_months):
        charge = min(_round(carrying * rate), _round(carrying - asset.salvage))
        if charge <= 0:
            break
        periods.append(charge)
        carrying -= charge
    if periods and sum(periods, Decimal("0")) < base:
        periods[-1] = _round(periods[-1] + (base - sum(periods, Decimal("0"))))
    return tuple(periods)


def expected_charge(asset: Asset, period_end: date) -> Decimal:
    """What this period's charge should be under the asset's own method."""
    elapsed = months_elapsed(asset, period_end)
    if elapsed <= 0 or elapsed > asset.useful_life_months:
        return Decimal("0.00")
    if asset.method == DECLINING_BALANCE:
        rate = monthly_rate(asset)
        base = asset.cost - asset.accumulated
        if base <= 0:
            return Decimal("0.00")
        charge = _round(base * rate)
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
