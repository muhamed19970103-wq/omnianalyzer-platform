"""Standard-cost variance: price and quantity, each reported on its own.

One net variance figure hides which of the two moved, and the move nobody sees is
the one nobody follows up. Every result carries the price variance, the quantity
variance and the total, plus the identity that ties them to actual minus standard
cost, so a reader can redo the arithmetic. A rounding difference is reported as
its own line instead of being pushed into one of the two variances.

Sign convention: a variance is actual minus standard, so a positive figure means
the cost came out above standard (unfavourable) and a negative one below it.
Amounts are Decimal under the project's rounding law; a float is refused rather
than quietly converted.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from decimal import Decimal
from typing import Any

from omni.fiscal.money import ZERO, as_decimal
from omni.fiscal.settings import MoneySettings

__all__ = [
    "FAVOURABLE",
    "LABELS_AR",
    "ON_STANDARD",
    "UNFAVOURABLE",
    "VarianceError",
    "standard_cost_variance",
    "variance_report",
]

FAVOURABLE = "favourable"
UNFAVOURABLE = "unfavourable"
ON_STANDARD = "on_standard"

#: The word a screen or a report shows for each direction.
LABELS_AR: Mapping[str, str] = {
    UNFAVOURABLE: "غير مفيد",
    FAVOURABLE: "مفيد",
    ON_STANDARD: "مطابق",
}

_NOTE_AR = (
    "الفرق = الفعلي - المعياري. الموجب يعني أن التكلفة زادت عن المعيار (غير مفيد)، "
    "والسالب يعني أنها قلت عنه (مفيد). "
    "فرق السعر = (السعر الفعلي - السعر المعياري) × الكمية الفعلية، "  # noqa: RUF001 - multiplication sign in the formula
    "وفرق الكمية = (الكمية الفعلية - الكمية المعيارية) × السعر المعياري، "  # noqa: RUF001 - multiplication sign in the formula
    "ومجموعهما = فرق التكلفة الكلي."
)

_FIELDS = ("standard_price", "standard_quantity", "actual_price", "actual_quantity")


class VarianceError(ValueError):
    """Raised when a variance cannot be computed from the figures given."""


def _figure(line: Mapping[str, Any], key: str, label: str) -> Decimal:
    if key not in line:
        raise VarianceError(f"{label or 'the line'}: figure {key!r} is missing")
    value = as_decimal(line[key], field=f"{label + ': ' if label else ''}{key}")
    if value < ZERO:
        raise VarianceError(
            f"{label or 'the line'}: {key} is negative ({value}); variance needs actual figures"
        )
    return value


def _direction(total: Decimal) -> str:
    if total > ZERO:
        return UNFAVOURABLE
    if total < ZERO:
        return FAVOURABLE
    return ON_STANDARD


def standard_cost_variance(
    standard_price: Any,
    standard_quantity: Any,
    actual_price: Any,
    actual_quantity: Any,
    *,
    label: str = "",
    settings: MoneySettings | None = None,
    currency: str | None = None,
) -> dict[str, Any]:
    """Split one line's cost variance into its price and quantity parts."""
    cfg = settings or MoneySettings()
    price = as_decimal(standard_price, field="standard_price")
    quantity = as_decimal(standard_quantity, field="standard_quantity")
    actual = as_decimal(actual_price, field="actual_price")
    used = as_decimal(actual_quantity, field="actual_quantity")
    for name, value in (
        ("standard_price", price),
        ("standard_quantity", quantity),
        ("actual_price", actual),
        ("actual_quantity", used),
    ):
        if value < ZERO:
            raise VarianceError(f"{label or 'the line'}: {name} is negative ({value})")

    standard_cost = price * quantity
    actual_cost = actual * used
    price_variance = (actual - price) * used
    quantity_variance = (used - quantity) * price
    total = price_variance + quantity_variance

    rounded_price = cfg.round(price_variance, currency)
    rounded_quantity = cfg.round(quantity_variance, currency)
    rounded_total = cfg.round(total, currency)
    residual = rounded_total - (rounded_price + rounded_quantity)
    direction = _direction(rounded_total)

    return {
        "label": label,
        "standard_price": str(price),
        "standard_quantity": str(quantity),
        "actual_price": str(actual),
        "actual_quantity": str(used),
        "standard_cost": str(cfg.round(standard_cost, currency)),
        "actual_cost": str(cfg.round(actual_cost, currency)),
        "price_variance": str(rounded_price),
        "quantity_variance": str(rounded_quantity),
        "total_variance": str(rounded_total),
        "rounding_residual": str(residual),
        "direction": direction,
        "direction_ar": LABELS_AR[direction],
        "settings": {"law": cfg.law, "places": cfg.places_for(currency)},
        "note_ar": _NOTE_AR,
    }


def variance_report(
    lines: Iterable[Mapping[str, Any]],
    *,
    settings: MoneySettings | None = None,
    currency: str | None = None,
) -> dict[str, Any]:
    """Variance for each line, the totals, and which lines went the wrong way."""
    cfg = settings or MoneySettings()
    results: list[dict[str, Any]] = []
    for index, line in enumerate(lines):
        if not isinstance(line, Mapping):
            raise VarianceError(f"line {index + 1} is not a mapping of figures")
        label = str(line.get("label") or f"line {index + 1}")
        figures = {key: _figure(line, key, label) for key in _FIELDS}
        results.append(
            standard_cost_variance(
                figures["standard_price"],
                figures["standard_quantity"],
                figures["actual_price"],
                figures["actual_quantity"],
                label=label,
                settings=cfg,
                currency=currency,
            )
        )
    if not results:
        raise VarianceError("the report needs at least one line")

    def _sum(field: str) -> Decimal:
        return sum((Decimal(str(result[field])) for result in results), ZERO)

    price_total = _sum("price_variance")
    quantity_total = _sum("quantity_variance")
    total = _sum("total_variance")
    direction = _direction(total)
    return {
        "lines": results,
        "totals": {
            "price_variance": str(price_total),
            "quantity_variance": str(quantity_total),
            "total_variance": str(total),
            "rounding_residual": str(_sum("rounding_residual")),
            "direction": direction,
            "direction_ar": LABELS_AR[direction],
        },
        "unfavourable_lines": [
            result["label"] for result in results if result["direction"] == UNFAVOURABLE
        ],
        "favourable_lines": [
            result["label"] for result in results if result["direction"] == FAVOURABLE
        ],
        "settings": {"law": cfg.law, "places": cfg.places_for(currency)},
        "note_ar": _NOTE_AR,
    }
