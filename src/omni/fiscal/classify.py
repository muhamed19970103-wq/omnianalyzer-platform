"""Rule-driven expense classification.

A classification rule is data: an id, a set of conditions on the line, and the
category it assigns. Rules are tried in the order the config declares them and
the first match wins, so the order is part of the rule and is reported. A line
no rule matches stays «غير محدد» with the reason that nothing matched, because
guessing a category is exactly the mistake this module exists to avoid.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from omni.fiscal.money import as_decimal

__all__ = ["ClassificationRule", "ClassifiedLine", "ClassifyError", "classify", "load_rules"]

UNCLASSIFIED = "غير محدد"


class ClassifyError(ValueError):
    """Raised when a rule set cannot be used as written."""


@dataclass(frozen=True)
class ClassificationRule:
    """One rule: conditions on a line and the category it assigns."""

    rule_id: str
    category: str
    keywords: tuple[str, ...] = ()
    min_amount: Decimal | None = None
    max_amount: Decimal | None = None
    accounts: tuple[str, ...] = ()

    def matches(self, description: str, amount: Decimal, account: str) -> bool:
        """True when every declared condition on this rule holds."""
        text = description.lower()
        if self.keywords and not any(word.lower() in text for word in self.keywords):
            return False
        if self.accounts and account not in self.accounts:
            return False
        if self.min_amount is not None and amount < self.min_amount:
            return False
        return not (self.max_amount is not None and amount > self.max_amount)


@dataclass(frozen=True)
class ClassifiedLine:
    """One line with its category and the rule that assigned it."""

    description: str
    amount: Decimal
    account: str
    category: str
    rule_id: str
    reason_ar: str

    def to_dict(self) -> dict[str, Any]:
        """Canonical, JSON-safe form."""
        return {
            "description": self.description,
            "amount": str(self.amount),
            "account": self.account,
            "category": self.category,
            "rule_id": self.rule_id,
            "reason_ar": self.reason_ar,
        }


def load_rules(raw: Iterable[Mapping[str, Any]]) -> tuple[ClassificationRule, ...]:
    """Read rules from config, refusing a rule with no id or no category."""
    rules: list[ClassificationRule] = []
    seen: set[str] = set()
    for index, entry in enumerate(raw):
        rule_id = str(entry.get("rule_id") or "").strip()
        category = str(entry.get("category") or "").strip()
        if not rule_id or not category:
            raise ClassifyError(f"rule {index} needs both rule_id and category")
        if rule_id in seen:
            raise ClassifyError(f"duplicate rule_id {rule_id!r}")
        seen.add(rule_id)
        rules.append(
            ClassificationRule(
                rule_id=rule_id,
                category=category,
                keywords=tuple(str(word) for word in entry.get("keywords") or ()),
                min_amount=as_decimal(entry["min_amount"], field=f"{rule_id}.min_amount")
                if entry.get("min_amount") is not None
                else None,
                max_amount=as_decimal(entry["max_amount"], field=f"{rule_id}.max_amount")
                if entry.get("max_amount") is not None
                else None,
                accounts=tuple(str(code) for code in entry.get("accounts") or ()),
            )
        )
    return tuple(rules)


def classify(
    lines: Sequence[Mapping[str, Any]], rules: Sequence[ClassificationRule]
) -> dict[str, Any]:
    """Classify every line, first matching rule wins, and report the totals."""
    out: list[ClassifiedLine] = []
    for index, line in enumerate(lines):
        description = str(line.get("description") or "")
        amount = as_decimal(line.get("amount"), field=f"amount[{index}]")
        account = str(line.get("account") or "")
        for rule in rules:
            if rule.matches(description, amount, account):
                out.append(
                    ClassifiedLine(
                        description=description,
                        amount=amount,
                        account=account,
                        category=rule.category,
                        rule_id=rule.rule_id,
                        reason_ar=f"طابقت القاعدة {rule.rule_id}",
                    )
                )
                break
        else:
            out.append(
                ClassifiedLine(
                    description=description,
                    amount=amount,
                    account=account,
                    category=UNCLASSIFIED,
                    rule_id="",
                    reason_ar="لم تطابق أي قاعدة معلنة، فبقيت غير محددة",
                )
            )
    totals: dict[str, Decimal] = {}
    for item in out:
        totals[item.category] = totals.get(item.category, Decimal("0")) + item.amount
    return {
        "lines": [item.to_dict() for item in out],
        "count": len(out),
        "unclassified": sum(1 for item in out if item.category == UNCLASSIFIED),
        "totals": {key: str(value) for key, value in sorted(totals.items())},
    }
