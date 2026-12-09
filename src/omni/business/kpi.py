"""KPI library: named ratios that declare their inputs and refuse a zero base.

Every KPI carries its written formula, the inputs it needs and a function over
Decimal inputs. A missing input is refused by name, so a report never shows a
ratio built from a silently defaulted zero.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

__all__ = ["KPI_LIBRARY", "Kpi", "KpiError", "compute", "compute_all", "get"]


class KpiError(ValueError):
    """A KPI could not be computed from the inputs given."""


@dataclass(frozen=True)
class Kpi:
    """One named ratio."""

    name: str
    formula: str
    requires: tuple[str, ...]
    unit: str
    fn: Callable[[Mapping[str, Decimal]], Decimal]

    def to_dict(self) -> dict[str, Any]:
        """Canonical, JSON-safe form."""
        return {
            "name": self.name,
            "formula": self.formula,
            "requires": list(self.requires),
            "unit": self.unit,
        }


def _div(numerator: Decimal, denominator: Decimal, name: str) -> Decimal:
    """Divide, refusing a zero base by the KPI's name."""
    if denominator == Decimal("0"):
        raise KpiError(f"{name}: the base of the ratio is zero")
    return numerator / denominator


def _gross_margin(v: Mapping[str, Decimal]) -> Decimal:
    return _div(v["revenue"] - v["cogs"], v["revenue"], "gross_margin")


def _net_margin(v: Mapping[str, Decimal]) -> Decimal:
    return _div(v["net_profit"], v["revenue"], "net_margin")


def _current_ratio(v: Mapping[str, Decimal]) -> Decimal:
    return _div(v["current_assets"], v["current_liabilities"], "current_ratio")


def _quick_ratio(v: Mapping[str, Decimal]) -> Decimal:
    return _div(v["current_assets"] - v["inventory"], v["current_liabilities"], "quick_ratio")


def _roe(v: Mapping[str, Decimal]) -> Decimal:
    return _div(v["net_profit"], v["equity"], "return_on_equity")


def _roa(v: Mapping[str, Decimal]) -> Decimal:
    return _div(v["net_profit"], v["total_assets"], "return_on_assets")


def _debt_to_equity(v: Mapping[str, Decimal]) -> Decimal:
    return _div(v["total_liabilities"], v["equity"], "debt_to_equity")


def _inventory_turnover(v: Mapping[str, Decimal]) -> Decimal:
    return _div(v["cogs"], v["average_inventory"], "inventory_turnover")


def _dso(v: Mapping[str, Decimal]) -> Decimal:
    days = _div(v["receivables"], v["revenue"], "days_sales_outstanding")
    return days * Decimal("365")


def _dpo(v: Mapping[str, Decimal]) -> Decimal:
    days = _div(v["payables"], v["cogs"], "days_payable_outstanding")
    return days * Decimal("365")


def _asset_turnover(v: Mapping[str, Decimal]) -> Decimal:
    return _div(v["revenue"], v["total_assets"], "asset_turnover")


def _opex_ratio(v: Mapping[str, Decimal]) -> Decimal:
    return _div(v["operating_expenses"], v["revenue"], "operating_expense_ratio")


def _interest_cover(v: Mapping[str, Decimal]) -> Decimal:
    return _div(v["ebit"], v["interest_expense"], "interest_cover")


#: The shipped library, in a fixed order so a report is stable.
KPI_LIBRARY: tuple[Kpi, ...] = (
    Kpi(
        "gross_margin",
        "(revenue - cogs) / revenue",
        ("revenue", "cogs"),
        "ratio",
        _gross_margin,
    ),
    Kpi("net_margin", "net_profit / revenue", ("net_profit", "revenue"), "ratio", _net_margin),
    Kpi(
        "current_ratio",
        "current_assets / current_liabilities",
        ("current_assets", "current_liabilities"),
        "times",
        _current_ratio,
    ),
    Kpi(
        "quick_ratio",
        "(current_assets - inventory) / current_liabilities",
        ("current_assets", "inventory", "current_liabilities"),
        "times",
        _quick_ratio,
    ),
    Kpi(
        "return_on_equity",
        "net_profit / equity",
        ("net_profit", "equity"),
        "ratio",
        _roe,
    ),
    Kpi(
        "return_on_assets",
        "net_profit / total_assets",
        ("net_profit", "total_assets"),
        "ratio",
        _roa,
    ),
    Kpi(
        "debt_to_equity",
        "total_liabilities / equity",
        ("total_liabilities", "equity"),
        "times",
        _debt_to_equity,
    ),
    Kpi(
        "inventory_turnover",
        "cogs / average_inventory",
        ("cogs", "average_inventory"),
        "times",
        _inventory_turnover,
    ),
    Kpi(
        "days_sales_outstanding",
        "receivables / revenue * 365",
        ("receivables", "revenue"),
        "days",
        _dso,
    ),
    Kpi(
        "days_payable_outstanding",
        "payables / cogs * 365",
        ("payables", "cogs"),
        "days",
        _dpo,
    ),
    Kpi(
        "asset_turnover",
        "revenue / total_assets",
        ("revenue", "total_assets"),
        "times",
        _asset_turnover,
    ),
    Kpi(
        "operating_expense_ratio",
        "operating_expenses / revenue",
        ("operating_expenses", "revenue"),
        "ratio",
        _opex_ratio,
    ),
    Kpi(
        "interest_cover",
        "ebit / interest_expense",
        ("ebit", "interest_expense"),
        "times",
        _interest_cover,
    ),
)

_BY_NAME: dict[str, Kpi] = {kpi.name: kpi for kpi in KPI_LIBRARY}


def get(name: str) -> Kpi:
    """Return one KPI by name, refusing an unknown name."""
    try:
        return _BY_NAME[name]
    except KeyError as exc:
        raise KpiError(f"unknown KPI {name!r}; known: {sorted(_BY_NAME)}") from exc


def _read(name: str, value: object) -> Decimal:
    """Read one input as an exact Decimal."""
    if isinstance(value, Decimal):
        return value
    if isinstance(value, float):
        raise KpiError(f"{name} is a float; pass a str or Decimal")
    try:
        return Decimal(str(value))
    except Exception as exc:
        raise KpiError(f"{name}={value!r} is not a number") from exc


def compute(
    name: str,
    values: Mapping[str, object],
    *,
    places: int | None = 4,
) -> Decimal:
    """Compute one KPI, refusing a missing input by name."""
    kpi = get(name)
    missing = [key for key in kpi.requires if key not in values]
    if missing:
        raise KpiError(f"{kpi.name} needs {missing}")
    inputs = {key: _read(key, values[key]) for key in kpi.requires}
    result = kpi.fn(inputs)
    if places is None:
        return result
    quantum = Decimal(1).scaleb(-places)
    return result.quantize(quantum, rounding=ROUND_HALF_UP)


def compute_all(
    values: Mapping[str, object],
    *,
    places: int | None = 4,
) -> dict[str, Decimal | None]:
    """Compute every KPI the inputs allow; the rest come back as None."""
    out: dict[str, Decimal | None] = {}
    for kpi in KPI_LIBRARY:
        if any(key not in values for key in kpi.requires):
            out[kpi.name] = None
            continue
        try:
            out[kpi.name] = compute(kpi.name, values, places=places)
        except KpiError:
            out[kpi.name] = None
    return out
