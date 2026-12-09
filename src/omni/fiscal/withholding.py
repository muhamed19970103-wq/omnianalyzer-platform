"""Withholding checks driven by a declared rule set.

Egyptian withholding (خصم وإضافة) rates live in the income tax law, not the VAT
law, so this module ships with no rates of its own. It takes a rule set that
names, for each payment type, a rate, the source it came from, and whether that
source has been checked against the official text. A rule whose source is not
marked as checked still computes, but the result carries the «لم يُختبر»
marker so it cannot be mistaken for a verified rate.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from omni.fiscal.money import ZERO, as_decimal, round_by_law

__all__ = ["WithholdingError", "WithholdingRule", "check", "compute", "load_rules"]

UNVERIFIED = "لم يُختبر"


class WithholdingError(ValueError):
    """Raised when a withholding rule cannot be used as written."""


@dataclass(frozen=True)
class WithholdingRule:
    """One payment type's rate and where it came from."""

    payment_type: str
    rate: Decimal
    source_id: str
    citation: str
    verified: bool = False
    threshold: Decimal | None = None

    @property
    def status_ar(self) -> str:
        """``مُتحقق`` or ``لم يُختبر`` with the source named."""
        return "مُتحقق" if self.verified else f"{UNVERIFIED} مقابل المصدر الرسمي"

    def to_dict(self) -> dict[str, Any]:
        """Canonical, JSON-safe form."""
        return {
            "payment_type": self.payment_type,
            "rate": str(self.rate),
            "source_id": self.source_id,
            "citation": self.citation,
            "verified": self.verified,
            "status_ar": self.status_ar,
            "threshold": str(self.threshold) if self.threshold is not None else None,
        }


def load_rules(raw: Iterable[Mapping[str, Any]]) -> dict[str, WithholdingRule]:
    """Read rules keyed by payment type, refusing a duplicate or an out-of-range rate."""
    rules: dict[str, WithholdingRule] = {}
    for index, entry in enumerate(raw):
        payment_type = str(entry.get("payment_type") or "").strip()
        if not payment_type:
            raise WithholdingError(f"rule {index} has no payment_type")
        if payment_type in rules:
            raise WithholdingError(f"duplicate payment_type {payment_type!r}")
        rate = as_decimal(entry.get("rate"), field=f"{payment_type}.rate")
        if not (ZERO <= rate <= Decimal("1")):
            raise WithholdingError(f"{payment_type} rate {rate} is outside 0 to 1")
        source_id = str(entry.get("source_id") or "").strip()
        if not source_id:
            raise WithholdingError(f"{payment_type} has no source_id")
        threshold = (
            as_decimal(entry["threshold"], field=f"{payment_type}.threshold")
            if entry.get("threshold") is not None
            else None
        )
        rules[payment_type] = WithholdingRule(
            payment_type=payment_type,
            rate=rate,
            source_id=source_id,
            citation=str(entry.get("citation") or ""),
            verified=bool(entry.get("verified", False)),
            threshold=threshold,
        )
    return rules


def compute(
    amount: str | Decimal, rule: WithholdingRule, *, places: int = 2, law: str = "half_up"
) -> Decimal:
    """Withholding due on ``amount`` under ``rule``.

    Below the rule's declared threshold the amount due is zero, and that zero
    is a computed answer, not a missing one.
    """
    value = as_decimal(amount, field="amount")
    if value < ZERO:
        raise WithholdingError("a negative amount cannot be withheld from")
    if rule.threshold is not None and value < rule.threshold:
        return Decimal("0")
    return round_by_law(value * rule.rate, law, places=places)


def check(
    amount: str | Decimal,
    recorded: str | Decimal,
    rule: WithholdingRule,
    *,
    tolerance: str | Decimal = "0.00",
    places: int = 2,
) -> dict[str, Any]:
    """Compare a recorded withholding figure against the computed one."""
    expected = compute(amount, rule, places=places)
    actual = as_decimal(recorded, field="recorded")
    tol = as_decimal(tolerance, field="tolerance")
    difference = actual - expected
    if difference == ZERO:
        verdict = "مطابق"
    elif abs(difference) <= tol:
        verdict = "فرق داخل السماحية"
    else:
        verdict = "فرق حقيقي"
    return {
        "payment_type": rule.payment_type,
        "amount": str(as_decimal(amount, field="amount")),
        "rate": str(rule.rate),
        "expected": str(expected),
        "recorded": str(actual),
        "difference": str(difference),
        "verdict": verdict,
        "rule_status_ar": rule.status_ar,
        "source_id": rule.source_id,
        "citation": rule.citation,
    }
