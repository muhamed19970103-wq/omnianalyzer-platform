"""Transfer-pricing data preparation.

This module does not price anything and does not judge whether a price is at
arm's length. It assembles the facts a file needs: who the counterparty is,
what was transacted, how much, and whether a document exists for it. Missing
documentation is reported as missing, not as compliant, and the share of
related-party revenue is computed so the reader sees materiality.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from decimal import Decimal
from typing import Any

from omni.fiscal.money import ZERO, as_decimal
from omni.fiscal.settings import MoneySettings

__all__ = ["TransferPricingError", "prepare"]

REQUIRED_FIELDS = ("counterparty", "category", "amount", "documented")

#: The spellings a ``documented`` column may carry. A spreadsheet cell that reads
#: "false", "لا" or "0" is not a document, and reading it for truthiness would
#: turn it into one: every non-empty string is true, so the gap would vanish.
_TRUE_WORDS = frozenset({"true", "yes", "y", "1", "نعم", "موثق", "موثّق"})
_FALSE_WORDS = frozenset({"false", "no", "n", "0", "لا", "غير موثق", "غير موثّق"})


class TransferPricingError(ValueError):
    """Raised when the data cannot be assembled as given."""


def _documented(value: Any, index: int) -> bool:
    """Read a ``documented`` flag as yes or no, refusing anything else.

    A bool, or an int 0/1, is the value itself. A string is read from the two
    word lists above. Anything else (a blank cell, "N/A", a date) is refused by
    name, because the two wrong guesses here are opposite: a real gap reported as
    documented, or a documented transaction reported as a gap.
    """
    if isinstance(value, bool):
        return value
    if isinstance(value, int) and value in {0, 1}:
        return bool(value)
    text = str(value).strip().lower()
    if text in _TRUE_WORDS:
        return True
    if text in _FALSE_WORDS:
        return False
    raise TransferPricingError(
        f"transaction {index}: documented={value!r} is not a yes/no value; "
        "pass true/false, 1/0, نعم/لا"
    )


def prepare(
    transactions: Iterable[Mapping[str, Any]],
    *,
    revenue: str | Decimal,
    documentation_threshold: str | Decimal = "0",
    settings: MoneySettings | None = None,
) -> dict[str, Any]:
    """Summarise related-party transactions for a file.

    Each transaction needs a counterparty, a category, an amount and a
    ``documented`` flag. A transaction at or above ``documentation_threshold``
    with no document is listed as a documentation gap with its amount; the
    boundary is inclusive, so an amount exactly equal to the threshold needs a
    document, and the answer says so in ``threshold_inclusive``.

    ``share_of_revenue_percent`` is a percentage, and it is rounded under the
    project's declared rounding law like every other figure here: the decimal
    context's default is banker's rounding, which would turn 12.345% into 12.34%
    while every other amount in the project rounds half up.
    """
    cfg = settings or MoneySettings()
    revenue_value = as_decimal(revenue, field="revenue")
    if revenue_value < ZERO:
        raise TransferPricingError("revenue cannot be negative")
    threshold = as_decimal(documentation_threshold, field="documentation_threshold")

    rows: list[dict[str, Any]] = []
    by_counterparty: dict[str, Decimal] = {}
    by_category: dict[str, Decimal] = {}
    gaps: list[dict[str, Any]] = []
    total = ZERO
    for index, item in enumerate(transactions):
        for field in REQUIRED_FIELDS:
            if field not in item:
                raise TransferPricingError(f"transaction {index} is missing {field!r}")
        amount = as_decimal(item["amount"], field=f"amount[{index}]")
        if amount < ZERO:
            raise TransferPricingError(f"transaction {index} has a negative amount")
        counterparty = str(item["counterparty"])
        category = str(item["category"])
        documented = _documented(item["documented"], index)
        total += amount
        by_counterparty[counterparty] = by_counterparty.get(counterparty, ZERO) + amount
        by_category[category] = by_category.get(category, ZERO) + amount
        if not documented and amount >= threshold:
            gaps.append(
                {
                    "counterparty": counterparty,
                    "category": category,
                    "amount": str(amount),
                    "reason_ar": "معاملة أعلى من حد التوثيق المعلن وبلا مستند",
                }
            )
        rows.append(
            {
                "counterparty": counterparty,
                "category": category,
                "amount": str(amount),
                "documented": documented,
            }
        )

    share = (total / revenue_value * Decimal(100)) if revenue_value else None
    return {
        "transactions": rows,
        "count": len(rows),
        "total": str(total),
        "revenue": str(revenue_value),
        "share_of_revenue_percent": str(cfg.round(share)) if share is not None else None,
        "share_rounding": {"law": cfg.law, "places": cfg.places},
        "by_counterparty": {key: str(value) for key, value in sorted(by_counterparty.items())},
        "by_category": {key: str(value) for key, value in sorted(by_category.items())},
        "documentation_gaps": gaps,
        "documentation_gap_count": len(gaps),
        "threshold": str(threshold),
        "threshold_inclusive": True,
    }
