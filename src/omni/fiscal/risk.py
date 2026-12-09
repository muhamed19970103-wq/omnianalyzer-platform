"""Risk scoring with transparent rules.

A score is the sum of the weights of the rules that fired, and every firing is
reported with the rule id, its weight, and the reason it fired. A rule that did
not fire is reported too, so the reader sees the whole rubric and not only the
part that added up. The threshold that turns a score into a band comes from
config, not from code.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

__all__ = ["RiskReport", "RiskRule", "load_rules", "score"]


@dataclass(frozen=True)
class RiskRule:
    """One rule: a predicate over an item, a weight, and a reason."""

    rule_id: str
    weight: Decimal
    reason_ar: str
    predicate: Callable[[Mapping[str, Any]], bool]

    def to_dict(self) -> dict[str, Any]:
        """The rule as data, without its predicate."""
        return {"rule_id": self.rule_id, "weight": str(self.weight), "reason_ar": self.reason_ar}


@dataclass(frozen=True)
class RiskReport:
    """One item's score with every rule's outcome."""

    item_id: str
    score: Decimal
    band: str
    fired: tuple[dict[str, Any], ...]
    quiet: tuple[dict[str, Any], ...]

    def to_dict(self) -> dict[str, Any]:
        """Canonical, JSON-safe form."""
        return {
            "item_id": self.item_id,
            "score": str(self.score),
            "band": self.band,
            "fired": [dict(entry) for entry in self.fired],
            "quiet": [dict(entry) for entry in self.quiet],
        }


def load_rules(raw: Iterable[Mapping[str, Any]]) -> tuple[RiskRule, ...]:
    """Build rules from config entries that name a field, an operator and a value."""
    rules: list[RiskRule] = []
    for index, entry in enumerate(raw):
        rule_id = str(entry.get("rule_id") or "")
        field_name = str(entry.get("field") or "")
        operator = str(entry.get("op") or "")
        if not rule_id or not field_name or operator not in {"gt", "lt", "eq", "contains"}:
            raise ValueError(f"risk rule {index} needs rule_id, field and a known op")
        threshold = entry.get("value")
        weight = Decimal(str(entry.get("weight", "0")))
        reason = str(entry.get("reason_ar") or "")

        def predicate(
            item: Mapping[str, Any],
            *,
            field_name: str = field_name,
            operator: str = operator,
            threshold: Any = threshold,
        ) -> bool:
            value = item.get(field_name)
            if value is None:
                return False
            if operator == "contains":
                return str(threshold) in str(value)
            left = Decimal(str(value))
            right = Decimal(str(threshold))
            if operator == "gt":
                return left > right
            if operator == "lt":
                return left < right
            return left == right

        rules.append(
            RiskRule(rule_id=rule_id, weight=weight, reason_ar=reason, predicate=predicate)
        )
    return tuple(rules)


def score(
    item_id: str,
    item: Mapping[str, Any],
    rules: Sequence[RiskRule],
    *,
    bands: Sequence[tuple[Decimal, str]] = (
        (Decimal("0"), "منخفض"),
        (Decimal("5"), "متوسط"),
        (Decimal("10"), "مرتفع"),
    ),
) -> RiskReport:
    """Score one item, reporting every rule that fired and every one that did not."""
    fired: list[dict[str, Any]] = []
    quiet: list[dict[str, Any]] = []
    total = Decimal("0")
    for rule in rules:
        if rule.predicate(item):
            total += rule.weight
            fired.append({**rule.to_dict(), "contribution": str(rule.weight)})
        else:
            quiet.append({**rule.to_dict(), "contribution": "0"})
    band = bands[0][1]
    for threshold, label in bands:
        if total >= threshold:
            band = label
    return RiskReport(
        item_id=item_id, score=total, band=band, fired=tuple(fired), quiet=tuple(quiet)
    )
