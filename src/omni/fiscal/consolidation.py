"""Consolidation helpers: combine entities, then eliminate what is internal.

Entities are combined on their mapped standard accounts. Currency is not
converted here by assumption: an entity in a different currency must arrive
already converted, with the rate and its date recorded, because a consolidation
that silently mixes currencies is a wrong number that looks right.

Intercompany pairs are declared, never inferred from equal amounts: the caller
names the payable account in one entity and the receivable account in the
other, and only those are eliminated. A declared pair that does not agree is
reported with its exact difference rather than eliminated to zero.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from omni.fiscal.money import ZERO, as_decimal

__all__ = ["ConsolidationError", "Entity", "consolidate"]


class ConsolidationError(ValueError):
    """Raised when entities cannot be consolidated as given."""


@dataclass(frozen=True)
class Entity:
    """One entity's balances by standard account, in one currency."""

    name: str
    currency: str
    balances: Mapping[str, Decimal]
    conversion: Mapping[str, str] | None = None

    def to_dict(self) -> dict[str, Any]:
        """Canonical, JSON-safe form."""
        return {
            "name": self.name,
            "currency": self.currency,
            "balances": {key: str(value) for key, value in sorted(self.balances.items())},
            "conversion": dict(self.conversion) if self.conversion else None,
        }


def consolidate(
    entities: Iterable[Entity],
    *,
    currency: str,
    eliminations: Iterable[Mapping[str, Any]] = (),
) -> dict[str, Any]:
    """Combine entities and eliminate the declared intercompany pairs.

    Each elimination names ``debit_entity``, ``debit_account``, ``credit_entity``
    and ``credit_account``. The pair is eliminated by the smaller of the two
    sides, and any remainder stays in the report as an unexplained difference.
    """
    items = list(entities)
    if not items:
        raise ConsolidationError("no entities to consolidate")
    for entity in items:
        if entity.currency != currency and not entity.conversion:
            raise ConsolidationError(
                f"entity {entity.name!r} is in {entity.currency} and carries no conversion record"
            )

    combined: dict[str, Decimal] = {}
    for entity in items:
        for account, value in entity.balances.items():
            combined[account] = combined.get(account, ZERO) + as_decimal(value, field=account)

    eliminations_out: list[dict[str, Any]] = []
    for index, pair in enumerate(eliminations):
        debit_entity = str(pair.get("debit_entity") or "")
        credit_entity = str(pair.get("credit_entity") or "")
        debit_account = str(pair.get("debit_account") or "")
        credit_account = str(pair.get("credit_account") or "")
        left = next((entity for entity in items if entity.name == debit_entity), None)
        right = next((entity for entity in items if entity.name == credit_entity), None)
        if left is None or right is None:
            raise ConsolidationError(f"elimination {index} names an entity that is not in the set")
        debit_amount = as_decimal(left.balances.get(debit_account, ZERO), field=debit_account)
        credit_amount = as_decimal(right.balances.get(credit_account, ZERO), field=credit_account)
        eliminated = min(abs(debit_amount), abs(credit_amount))
        remainder = abs(debit_amount) - abs(credit_amount)
        combined[debit_account] = combined.get(debit_account, ZERO) - eliminated
        combined[credit_account] = combined.get(credit_account, ZERO) + eliminated
        eliminations_out.append(
            {
                "index": index + 1,
                "pair": f"{debit_entity}:{debit_account} / {credit_entity}:{credit_account}",
                "debit_balance": str(debit_amount),
                "credit_balance": str(credit_amount),
                "eliminated": str(eliminated),
                "difference": str(remainder),
                "explained": remainder == ZERO,
            }
        )

    total_debit = sum((value for value in combined.values() if value > ZERO), ZERO)
    total_credit = -sum((value for value in combined.values() if value < ZERO), ZERO)
    return {
        "currency": currency,
        "entities": [entity.to_dict() for entity in items],
        "entity_count": len(items),
        "combined": {key: str(value) for key, value in sorted(combined.items())},
        "eliminations": eliminations_out,
        "unexplained_eliminations": sum(1 for item in eliminations_out if not item["explained"]),
        "total_debit": str(total_debit),
        "total_credit": str(total_credit),
        "difference": str(total_debit - total_credit),
    }
