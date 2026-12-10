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
from datetime import date
from decimal import Decimal
from typing import Any

from omni.fiscal.money import ZERO, as_decimal, round_by_law
from omni.fiscal.settings import MoneySettings

__all__ = [
    "PAYMENT_TYPES",
    "RATE_KINDS",
    "UNVERIFIED",
    "WithholdingError",
    "WithholdingRule",
    "check",
    "compute",
    "load_rates",
    "load_rules",
]

UNVERIFIED = "لم يُختبر"

#: The payment types the shipped pack declares. A type outside this set is a
#: mistake, not a new category: a misspelling would otherwise read as a payment
#: type with no rule and quietly withhold nothing.
PAYMENT_TYPES: frozenset[str] = frozenset(
    {
        "agency_and_brokerage",
        "contracting_and_supplies",
        "cooperative_transport_members",
        "export_support_fund",
        "petroleum_telecom_etc_discounts",
        "purchases",
        "services",
        "tobacco_fertilizer_cement_grants",
    }
)

#: The kinds a standalone ``rates`` entry may declare (Article 70 professions).
RATE_KINDS: frozenset[str] = frozenset({"non_commercial_professions"})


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
    effective_from: date | None = None
    effective_to: date | None = None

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
            "effective_from": self.effective_from.isoformat() if self.effective_from else None,
            "effective_to": self.effective_to.isoformat() if self.effective_to else None,
        }


def _refuse_unknown(kind: str, value: str, known: Iterable[str]) -> None:
    """Refuse a type outside the closed set, naming the types that are available."""
    allowed = sorted(known)
    if value not in allowed:
        raise WithholdingError(
            f"{kind} {value!r} is not a known type; known types are: {', '.join(allowed)}"
        )


def _window(entry: Mapping[str, Any], label: str) -> tuple[date | None, date | None]:
    """The rule's declared ``from``/``to`` as dates, refused by name when unreadable."""
    parsed: list[date | None] = []
    for key in ("from", "to"):
        raw = entry.get(key)
        if raw is None:
            parsed.append(None)
            continue
        try:
            parsed.append(date.fromisoformat(str(raw)))
        except ValueError as exc:
            raise WithholdingError(f"{label} has an unreadable {key} date {raw!r}") from exc
    start, end = parsed
    if start is not None and end is not None and end < start:
        raise WithholdingError(f"{label} ends {end} before it starts {start}")
    return start, end


def load_rules(
    raw: Iterable[Mapping[str, Any]], *, known: Iterable[str] = PAYMENT_TYPES
) -> dict[str, WithholdingRule]:
    """Read rules keyed by payment type, refusing a duplicate or an out-of-range rate.

    ``known`` is the closed set of payment types. It defaults to the types the
    shipped pack declares, so a misspelt type is refused by name instead of
    becoming a category that silently matches nothing.
    """
    rules: dict[str, WithholdingRule] = {}
    for index, entry in enumerate(raw):
        payment_type = str(entry.get("payment_type") or "").strip()
        if not payment_type:
            raise WithholdingError(f"rule {index} has no payment_type")
        _refuse_unknown("payment type", payment_type, known)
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
        start, end = _window(entry, payment_type)
        rules[payment_type] = WithholdingRule(
            payment_type=payment_type,
            rate=rate,
            source_id=source_id,
            citation=str(entry.get("citation") or ""),
            verified=bool(entry.get("verified", False)),
            threshold=threshold,
            effective_from=start,
            effective_to=end,
        )
    return rules


def load_rates(
    raw: Iterable[Mapping[str, Any]], *, known: Iterable[str] = RATE_KINDS
) -> dict[str, WithholdingRule]:
    """Read standalone ``rates`` entries keyed by their kind.

    A rate entry is not a withholding rule: it names a ``kind`` (an Article 70
    profession, for one) rather than a payment type, and it may carry the
    statutory ``threshold`` below which nothing is withheld. Reading it here is
    what makes that threshold reachable from ``compute`` instead of sitting in a
    note nobody reads.
    """
    rules: dict[str, WithholdingRule] = {}
    for entry in raw:
        kind = str(entry.get("kind") or "").strip()
        if not kind:
            raise WithholdingError("a rate entry has no kind")
        _refuse_unknown("rate kind", kind, known)
        if kind in rules:
            raise WithholdingError(f"duplicate rate kind {kind!r}")
        threshold = (
            as_decimal(entry["threshold"], field=f"{kind}.threshold")
            if entry.get("threshold") is not None
            else None
        )
        start, end = _window(entry, kind)
        rules[kind] = WithholdingRule(
            payment_type=kind,
            rate=as_decimal(entry.get("rate"), field=f"{kind}.rate"),
            source_id=str(entry.get("source_id") or "").strip(),
            citation=str(entry.get("citation") or ""),
            verified=bool(entry.get("verified", False)),
            threshold=threshold,
            effective_from=start,
            effective_to=end,
        )
    return rules


def compute(
    amount: str | Decimal,
    rule: WithholdingRule,
    *,
    places: int | None = None,
    law: str | None = None,
    settings: MoneySettings | None = None,
    on: date | None = None,
) -> Decimal:
    """Withholding due on ``amount`` under ``rule``.

    Below the rule's declared threshold the amount due is zero, and that zero
    is a computed answer, not a missing one. The law and places come from
    ``settings`` unless the caller names them, so withholding rounds like the
    rest of the project instead of always half up.

    ``on`` is the payment date. When the caller gives one and the rule declares
    a window, a payment outside that window is refused by name: a 2015 payment
    must not be computed with a rate that only took effect in 2018. Leaving
    ``on`` out keeps the old behaviour, which is what a caller that already
    picked the rule by date wants.
    """
    if on is not None:
        if rule.effective_from and on < rule.effective_from:
            raise WithholdingError(
                f"{rule.payment_type} is not in force on {on}; the rule starts "
                f"{rule.effective_from}"
            )
        if rule.effective_to and on > rule.effective_to:
            raise WithholdingError(
                f"{rule.payment_type} is not in force on {on}; the rule ended {rule.effective_to}"
            )
    cfg = settings or MoneySettings()
    chosen_law = law if law is not None else cfg.law
    chosen_places = places if places is not None else cfg.places
    value = as_decimal(amount, field="amount")
    if value < ZERO:
        raise WithholdingError("a negative amount cannot be withheld from")
    if rule.threshold is not None and value < rule.threshold:
        return Decimal("0")
    return round_by_law(value * rule.rate, chosen_law, places=chosen_places)


def check(
    amount: str | Decimal,
    recorded: str | Decimal,
    rule: WithholdingRule,
    *,
    tolerance: str | Decimal = "0.00",
    places: int | None = None,
    law: str | None = None,
    settings: MoneySettings | None = None,
    on: date | None = None,
) -> dict[str, Any]:
    """Compare a recorded withholding figure against the computed one."""
    expected = compute(amount, rule, places=places, law=law, settings=settings, on=on)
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
