"""Ratios, vertical analysis and horizontal analysis.

Every ratio is returned with the formula it used and the figures it divided,
so a reader can redo the arithmetic. A ratio whose denominator is zero is
refused with the reason, never reported as infinity or as a blank.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from omni.fiscal.money import ZERO, as_decimal, round_by_law
from omni.fiscal.settings import MoneySettings

__all__ = ["Ratio", "RatioError", "compute_ratios", "horizontal_analysis", "vertical_analysis"]

DAYS_IN_YEAR = Decimal(365)


class RatioError(ValueError):
    """Raised when a ratio cannot be computed from the figures given."""


@dataclass(frozen=True)
class Ratio:
    """One ratio with the formula and the inputs behind it."""

    name: str
    value: Decimal
    formula: str
    inputs: Mapping[str, str]
    places: int = 4

    def to_dict(self) -> dict[str, Any]:
        """Canonical, JSON-safe form."""
        return {
            "name": self.name,
            "value": str(self.value),
            "formula": self.formula,
            "inputs": dict(self.inputs),
        }


def _figure(figures: Mapping[str, Any], key: str) -> Decimal:
    if key not in figures:
        raise RatioError(f"figure {key!r} is missing")
    return as_decimal(figures[key], field=key)


def _divide(
    name: str,
    numerator: Decimal,
    denominator: Decimal,
    formula: str,
    inputs: Mapping[str, str],
    *,
    places: int,
    law: str = "half_up",
) -> Ratio:
    if denominator == ZERO:
        raise RatioError(f"ratio {name!r} has a zero denominator: {formula}")
    return Ratio(
        name=name,
        value=round_by_law(numerator / denominator, law, places=places),
        formula=formula,
        inputs=dict(inputs),
        places=places,
    )


def compute_ratios(
    figures: Mapping[str, Any],
    *,
    places: int = 4,
    settings: MoneySettings | None = None,
) -> dict[str, Ratio]:
    """Compute the standard set of ratios from a mapping of figures.

    Only the ratios whose figures are all present are computed; a missing
    figure leaves that ratio out rather than filling it with zero. Ratios that
    need a denominator present but zero are refused by name.

    ``settings`` carries the project's rounding law. A project that declares
    another law must see it in the ratios too, or the same figures would round
    one way in a ratio and another way in the report beside it.
    """
    law = (settings or MoneySettings()).law
    out: dict[str, Ratio] = {}

    def has(*keys: str) -> bool:
        return all(key in figures for key in keys)

    if has("current_assets", "current_liabilities"):
        out["current_ratio"] = _divide(
            "current_ratio",
            _figure(figures, "current_assets"),
            _figure(figures, "current_liabilities"),
            "الأصول المتداولة ÷ الالتزامات المتداولة",
            {
                "current_assets": str(_figure(figures, "current_assets")),
                "current_liabilities": str(_figure(figures, "current_liabilities")),
            },
            places=places,
            law=law,
        )
    if has("current_assets", "inventory", "current_liabilities"):
        quick = _figure(figures, "current_assets") - _figure(figures, "inventory")
        out["quick_ratio"] = _divide(
            "quick_ratio",
            quick,
            _figure(figures, "current_liabilities"),
            "(الأصول المتداولة - المخزون) ÷ الالتزامات المتداولة",
            {
                "current_assets": str(_figure(figures, "current_assets")),
                "inventory": str(_figure(figures, "inventory")),
                "current_liabilities": str(_figure(figures, "current_liabilities")),
            },
            places=places,
            law=law,
        )
    if has("revenue", "gross_profit"):
        out["gross_margin"] = _divide(
            "gross_margin",
            _figure(figures, "gross_profit"),
            _figure(figures, "revenue"),
            "الربح الإجمالي ÷ الإيرادات",
            {
                "gross_profit": str(_figure(figures, "gross_profit")),
                "revenue": str(_figure(figures, "revenue")),
            },
            places=places,
            law=law,
        )
    if has("revenue", "net_profit"):
        out["net_margin"] = _divide(
            "net_margin",
            _figure(figures, "net_profit"),
            _figure(figures, "revenue"),
            "صافي الربح ÷ الإيرادات",
            {
                "net_profit": str(_figure(figures, "net_profit")),
                "revenue": str(_figure(figures, "revenue")),
            },
            places=places,
            law=law,
        )
    if has("total_debt", "total_equity"):
        out["debt_to_equity"] = _divide(
            "debt_to_equity",
            _figure(figures, "total_debt"),
            _figure(figures, "total_equity"),
            "إجمالي الالتزامات ÷ حقوق الملكية",
            {
                "total_debt": str(_figure(figures, "total_debt")),
                "total_equity": str(_figure(figures, "total_equity")),
            },
            places=places,
            law=law,
        )
    if has("receivables", "revenue"):
        out["dso_days"] = _divide(
            "dso_days",
            _figure(figures, "receivables") * DAYS_IN_YEAR,
            _figure(figures, "revenue"),
            "العملاء x 365 ÷ الإيرادات",
            {
                "receivables": str(_figure(figures, "receivables")),
                "revenue": str(_figure(figures, "revenue")),
            },
            places=2,
            law=law,
        )
    if has("payables", "cost_of_sales"):
        out["dpo_days"] = _divide(
            "dpo_days",
            _figure(figures, "payables") * DAYS_IN_YEAR,
            _figure(figures, "cost_of_sales"),
            "الموردون x 365 ÷ تكلفة المبيعات",
            {
                "payables": str(_figure(figures, "payables")),
                "cost_of_sales": str(_figure(figures, "cost_of_sales")),
            },
            places=2,
            law=law,
        )
    if has("inventory", "cost_of_sales"):
        out["dio_days"] = _divide(
            "dio_days",
            _figure(figures, "inventory") * DAYS_IN_YEAR,
            _figure(figures, "cost_of_sales"),
            "المخزون x 365 ÷ تكلفة المبيعات",
            {
                "inventory": str(_figure(figures, "inventory")),
                "cost_of_sales": str(_figure(figures, "cost_of_sales")),
            },
            places=2,
            law=law,
        )
    return out


def vertical_analysis(
    figures: Mapping[str, Any],
    *,
    base: str = "revenue",
    places: int = 2,
    settings: MoneySettings | None = None,
) -> dict[str, Any]:
    """Express every figure as a share of ``base``, in percent, under the project's law."""
    law = (settings or MoneySettings()).law
    base_value = _figure(figures, base)
    if base_value == ZERO:
        raise RatioError(f"vertical analysis base {base!r} is zero")
    shares = {}
    for key, value in figures.items():
        amount = as_decimal(value, field=key)
        shares[key] = str(round_by_law(amount / base_value * Decimal(100), law, places=places))
    return {"base": base, "base_value": str(base_value), "shares_percent": shares}


def horizontal_analysis(
    current: Mapping[str, Any],
    prior: Mapping[str, Any],
    *,
    places: int = 2,
    settings: MoneySettings | None = None,
) -> dict[str, Any]:
    """Absolute and percentage change for every figure present in both years."""
    law = (settings or MoneySettings()).law
    rows = {}
    for key, value in current.items():
        if key not in prior:
            continue
        now = as_decimal(value, field=key)
        before = as_decimal(prior[key], field=key)
        change = now - before
        if before == ZERO:
            percent = None
            note = "الأساس صفر، فالنسبة غير معرّفة ويُقرأ الفرق المطلق"
        else:
            percent = str(round_by_law(change / before * Decimal(100), law, places=places))
            note = ""
        rows[key] = {
            "current": str(now),
            "prior": str(before),
            "change": str(change),
            "change_percent": percent,
            "note": note,
        }
    return {"rows": rows, "count": len(rows)}
