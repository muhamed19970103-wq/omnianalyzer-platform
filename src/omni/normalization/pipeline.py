"""One entry point that normalizes a field of any kind and keeps its trail.

Callers that read a table or a document should not have to remember which
function to call for a name, a date or an amount, and they must not be able to
normalize something without leaving a trace. This module is that entry point:
it dispatches on the field's declared kind, returns one record with the value,
the trace and the Arabic explanation, and refuses a kind it does not know
instead of guessing.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

from omni.normalization.dates import read_date
from omni.normalization.money import MoneyPolicy, read_money
from omni.normalization.names import read_address, read_name
from omni.normalization.numbers import read_number
from omni.normalization.text import normalize_arabic_text
from omni.normalization.trace import NormalizationTrace

FieldKind = Literal["text", "name", "address", "number", "money", "date"]


@dataclass(frozen=True, slots=True)
class FieldPolicy:
    """What the caller declared about this field before reading it."""

    kind: FieldKind
    decimal_hint: str | None = None
    currency: str | None = None
    day_first: bool | None = None
    with_hijri: bool = False
    money: MoneyPolicy = field(default_factory=MoneyPolicy)

    def to_dict(self) -> dict[str, Any]:
        """Serialise the declared policy, so the report states its assumptions."""
        return {
            "kind": self.kind,
            "decimal_hint": self.decimal_hint,
            "currency": self.currency,
            "day_first": self.day_first,
            "with_hijri": self.with_hijri,
            "money": self.money.to_dict(),
        }


@dataclass(frozen=True, slots=True)
class NormalizedField:
    """One field, normalized, with the value to use and the reason it is that value."""

    field: str
    original: Any
    value: Any
    trace: NormalizationTrace
    policy: FieldPolicy
    code: str | None = None
    reason_ar: str = ""
    note_code: str | None = None
    note_ar: str = ""
    explanation_ar: str = ""

    @property
    def ok(self) -> bool:
        """True when the field was read without a refusal."""
        return self.code is None and self.value is not None

    def to_dict(self) -> dict[str, Any]:
        """Serialise for the report."""
        return {
            "field": self.field,
            "original": self.original if isinstance(self.original, str) else repr(self.original),
            "value": None if self.value is None else str(self.value),
            "code": self.code,
            "note_code": self.note_code,
            "policy": self.policy.to_dict(),
            "explanation_ar": self.explanation_ar,
            "trace": self.trace.to_dict(),
        }


def normalize_field(
    name: str,
    value: object,
    policy: FieldPolicy,
) -> NormalizedField:
    """Normalize one field by its declared kind, and keep the trail."""
    if policy.kind == "text":
        reading = normalize_arabic_text(str(value), mode="key")
        return NormalizedField(
            field=name,
            original=value,
            value=reading.key,
            trace=reading.trace,
            policy=policy,
            explanation_ar=reading.explain_ar(),
        )
    if policy.kind == "name":
        name_reading = read_name(str(value))
        return NormalizedField(
            field=name,
            original=value,
            value=name_reading.key,
            trace=name_reading.trace,
            policy=policy,
            explanation_ar=name_reading.explain_ar(),
        )
    if policy.kind == "address":
        address_reading = read_address(str(value))
        return NormalizedField(
            field=name,
            original=value,
            value=address_reading.key,
            trace=address_reading.trace,
            policy=policy,
            explanation_ar=address_reading.explain_ar(),
        )
    if policy.kind == "number":
        number_reading = read_number(str(value), decimal_hint=policy.decimal_hint)
        return NormalizedField(
            field=name,
            original=value,
            value=number_reading.value,
            trace=number_reading.trace,
            policy=policy,
            code=number_reading.code,
            reason_ar=number_reading.reason_ar,
            note_code=number_reading.note_code,
            note_ar=number_reading.note_ar,
            explanation_ar=number_reading.explain_ar(),
        )
    if policy.kind == "money":
        money_reading = read_money(str(value), currency=policy.currency, policy=policy.money)
        return NormalizedField(
            field=name,
            original=value,
            value=None if money_reading.amount is None else money_reading.amount.amount,
            trace=money_reading.trace,
            policy=policy,
            code=money_reading.code,
            reason_ar=money_reading.reason_ar,
            note_code=money_reading.note_code,
            note_ar=money_reading.note_ar,
            explanation_ar=money_reading.explain_ar(),
        )
    if policy.kind == "date":
        date_reading = read_date(
            str(value), day_first=policy.day_first, with_hijri=policy.with_hijri
        )
        return NormalizedField(
            field=name,
            original=value,
            value=date_reading.value,
            trace=date_reading.trace,
            policy=policy,
            code=date_reading.code,
            reason_ar=date_reading.reason_ar,
            explanation_ar=date_reading.explain_ar(),
        )
    raise ValueError(
        f"unknown field kind {policy.kind!r}; declare one of text, name, address, "
        "number, money or date"
    )
