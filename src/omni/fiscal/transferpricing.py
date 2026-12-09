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

__all__ = ["TransferPricingError", "prepare"]

REQUIRED_FIELDS = ("counterparty", "category", "amount", "documented")


class TransferPricingError(ValueError):
    """Raised when the data cannot be assembled as given."""


def prepare(
    transactions: Iterable[Mapping[str, Any]],
    *,
    revenue: str | Decimal,
    documentation_threshold: str | Decimal = "0",
) -> dict[str, Any]:
    """Summarise related-party transactions for a file.

    Each transaction needs a counterparty, a category, an amount and a
    ``documented`` flag. A transaction above ``documentation_threshold`` with no
    document is listed as a documentation gap with its amount.
    """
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
        documented = bool(item["documented"])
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
        "share_of_revenue_percent": str(share.quantize(Decimal("0.01")))
        if share is not None
        else None,
        "by_counterparty": {key: str(value) for key, value in sorted(by_counterparty.items())},
        "by_category": {key: str(value) for key, value in sorted(by_category.items())},
        "documentation_gaps": gaps,
        "documentation_gap_count": len(gaps),
        "threshold": str(threshold),
    }
