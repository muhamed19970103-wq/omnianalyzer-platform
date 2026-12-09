"""Cash flow by section, with the closing balance carried and scenarios stated.

A flow belongs to one of three sections, and the net change is the sum of the
section totals. The closing balance is the opening balance plus that change,
never a separately entered number, so the two cannot disagree. A scenario
applies declared multipliers to named lines, and every line it touches is
reported with its factor, so a reader can see what the case assumed.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

__all__ = [
    "CashFlowError",
    "CashFlowSummary",
    "Flow",
    "Scenario",
    "dscr",
    "runway_months",
    "scenario",
    "summarise",
]

SECTIONS: tuple[str, ...] = ("operating", "investing", "financing")


class CashFlowError(ValueError):
    """A cash-flow figure could not be computed from the inputs given."""


def _read(name: str, value: object) -> Decimal:
    """Read one amount as an exact Decimal, refusing a float."""
    if isinstance(value, Decimal):
        return value
    if isinstance(value, float):
        raise CashFlowError(f"{name} is a float; pass a str or Decimal")
    try:
        return Decimal(str(value))
    except Exception as exc:
        raise CashFlowError(f"{name}={value!r} is not a number") from exc


@dataclass(frozen=True)
class Flow:
    """One cash movement, signed, in one section."""

    section: str
    line: str
    amount: Decimal

    def __post_init__(self) -> None:
        """Read the amount exactly, so a string or int is accepted once here."""
        object.__setattr__(self, "amount", _read(f"{self.line} amount", self.amount))

    def to_dict(self) -> dict[str, Any]:
        """Canonical, JSON-safe form."""
        return {"section": self.section, "line": self.line, "amount": str(self.amount)}


@dataclass(frozen=True)
class CashFlowSummary:
    """Section totals, the net change, and the balance it produces."""

    sections: dict[str, Decimal]
    net_change: Decimal
    opening_balance: Decimal
    closing_balance: Decimal

    def to_dict(self) -> dict[str, Any]:
        """Canonical, JSON-safe form."""
        return {
            "sections": {key: str(value) for key, value in self.sections.items()},
            "net_change": str(self.net_change),
            "opening_balance": str(self.opening_balance),
            "closing_balance": str(self.closing_balance),
        }


def summarise(
    flows: Iterable[Flow],
    *,
    opening_balance: object = "0",
    places: int = 2,
) -> CashFlowSummary:
    """Add the flows by section and carry the balance forward."""
    opening = _read("opening_balance", opening_balance)
    totals: dict[str, Decimal] = {section: Decimal("0") for section in SECTIONS}
    for flow in flows:
        if flow.section not in SECTIONS:
            raise CashFlowError(f"section must be one of {SECTIONS}, not {flow.section!r}")
        totals[flow.section] += flow.amount
    quantum = Decimal(1).scaleb(-places)
    net = sum(totals.values(), Decimal("0"))
    return CashFlowSummary(
        sections={
            key: value.quantize(quantum, rounding=ROUND_HALF_UP) for key, value in totals.items()
        },
        net_change=net.quantize(quantum, rounding=ROUND_HALF_UP),
        opening_balance=opening.quantize(quantum, rounding=ROUND_HALF_UP),
        closing_balance=(opening + net).quantize(quantum, rounding=ROUND_HALF_UP),
    )


def dscr(
    *,
    net_profit: object,
    depreciation: object,
    interest: object,
    principal: object,
    places: int = 4,
) -> Decimal:
    """Debt service coverage: cash available over cash serviceable.

    The numerator is net profit plus depreciation plus interest; the
    denominator is interest plus principal due. A zero denominator is refused,
    because no coverage ratio exists without a payment to cover.
    """
    available = _read("net_profit", net_profit) + _read("depreciation", depreciation)
    available += _read("interest", interest)
    service = _read("interest", interest) + _read("principal", principal)
    if service == Decimal("0"):
        raise CashFlowError("dscr: interest plus principal is zero, so coverage is undefined")
    quantum = Decimal(1).scaleb(-places)
    return (available / service).quantize(quantum, rounding=ROUND_HALF_UP)


def runway_months(*, cash: object, monthly_burn: object, places: int = 2) -> Decimal | None:
    """Months of cash left at a stated burn; None when there is no burn.

    A burn of zero or less means the cash is not being consumed, so a runway
    number would be an invention; the answer is None and the caller says so.
    """
    balance = _read("cash", cash)
    burn = _read("monthly_burn", monthly_burn)
    if burn <= Decimal("0"):
        return None
    quantum = Decimal(1).scaleb(-places)
    return (balance / burn).quantize(quantum, rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class Scenario:
    """A case: the base lines, the factors applied, and the result."""

    name: str
    factors: dict[str, Decimal]
    lines: dict[str, Decimal]
    total: Decimal

    def to_dict(self) -> dict[str, Any]:
        """Canonical, JSON-safe form."""
        return {
            "name": self.name,
            "factors": {key: str(value) for key, value in self.factors.items()},
            "lines": {key: str(value) for key, value in self.lines.items()},
            "total": str(self.total),
        }


def scenario(
    name: str,
    base: Mapping[str, object],
    factors: Mapping[str, object],
    *,
    places: int = 2,
) -> Scenario:
    """Apply a factor per named line; an unknown line is refused.

    A line the factors do not name keeps its base amount, and the factors are
    kept in the result so the case can be re-read later.
    """
    if not base:
        raise CashFlowError("a scenario needs at least one base line")
    quantum = Decimal(1).scaleb(-places)
    read_base = {key: _read(key, value) for key, value in base.items()}
    unknown = sorted(set(factors) - set(read_base))
    if unknown:
        raise CashFlowError(f"scenario {name!r} names lines that do not exist: {unknown}")
    read_factors = {key: _read(key, value) for key, value in factors.items()}
    lines = {
        key: (amount * read_factors.get(key, Decimal("1"))).quantize(
            quantum, rounding=ROUND_HALF_UP
        )
        for key, amount in read_base.items()
    }
    return Scenario(
        name=name,
        factors=read_factors,
        lines=lines,
        total=sum(lines.values(), Decimal("0")).quantize(quantum, rounding=ROUND_HALF_UP),
    )
