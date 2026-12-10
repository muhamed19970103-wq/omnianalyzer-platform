"""One entry point that normalizes a field of any kind and keeps its trail.

Callers that read a table or a document should not have to remember which
function to call for a name, a date or an amount, and they must not be able to
normalize something without leaving a trace. This module is that entry point:
it dispatches on the field's declared kind, returns one record with the value,
the trace and the Arabic explanation, and refuses a kind it does not know
instead of guessing.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Final, Literal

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
    #: True when the cell was written as a percentage ("12%"), so ``value`` is 12
    #: and the fraction of one is ``as_fraction``. Both were read by the reader and
    #: then dropped here, so a column mixing "12%" with "12.5" came out as two plain
    #: numbers with nothing said.
    percent: bool = False
    #: ``value / 100`` when ``percent`` is true, else ``None``.
    as_fraction: Decimal | None = None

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
            "percent": self.percent,
            "as_fraction": None if self.as_fraction is None else str(self.as_fraction),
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
            percent=number_reading.percent,
            as_fraction=number_reading.as_fraction(),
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


#: The code a column carries when it mixes percentages with plain numbers.
MIXED_PERCENT_CODE: Final[str] = "OMNI-NRM-023"


def mixed_percent_note(fields: Sequence[NormalizedField]) -> tuple[str, str] | None:
    """The note a column carries when some of its cells are percentages and some are not.

    ``read_rate`` reads ``12%`` as 12 with the fraction of one in ``as_fraction``,
    and reads ``12.5`` as 12.5 with no percent at all. Put the two in one column and
    every total taken from it is meaningless: the 12 enters as 12, the 12.5 enters
    as 12.5, and neither is a fraction of one. The note is written for the column,
    because that is what the user fixes, and it says what the sum in front of them
    already is, not only what the rule is.
    """
    percents = [item for item in fields if item.percent]
    plain = [item for item in fields if item.ok and not item.percent]
    if not percents or not plain:
        return None
    sample_percent = percents[0]
    sample_plain = plain[0]
    fraction = sample_percent.as_fraction
    message = (
        f"العمود «{sample_percent.field}» بيخلط نسب مكتوبة بالنسبة المئوية بأرقام مجرّدة: "
        f"«{sample_percent.original}» بتدخل كـ{sample_percent.value}"
        + (f" (نسبتها من الواحد {fraction})" if fraction is not None else "")
        + f"، و«{sample_plain.original}» بتدخل كـ{sample_plain.value} ومش نسبة. "
        "أي مجموع أو متوسط على العمود ده مش معناه حاجة: النسبة داخلة برقمها مش بكسرها، "
        "والرقم المجرّد مش نسبة. وحّد الشكل في الملف (كل الخلايا نسبة أو كلها أرقام) "
        "وبعدين احسب."
    )
    return MIXED_PERCENT_CODE, message
