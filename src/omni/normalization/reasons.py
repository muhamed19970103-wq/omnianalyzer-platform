"""Why a normalization refused a value, in Arabic and with a code.

A rejection is a result, not an exception: the caller gets the code and an
Arabic sentence it can show the user. The codes live in their own ``OMNI-NRM``
range so that a normalization refusal is never confused with a validation
finding about data that was read successfully.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Final


@dataclass(frozen=True, slots=True)
class Reason:
    """One refusal or caveat: a code, and the two sentences that explain it."""

    code: str
    message_ar: str
    message_en: str

    def to_dict(self) -> dict[str, Any]:
        """Serialise for the report."""
        return {"code": self.code, "message_ar": self.message_ar, "message_en": self.message_en}


_REASONS: Final[tuple[Reason, ...]] = (
    Reason(
        "OMNI-NRM-001",
        "القيمة ليست نصًا، فلا يمكن تطبيعها كنص",
        "the value is not text, so it cannot be normalized as text",
    ),
    Reason(
        "OMNI-NRM-010",
        "المبلغ غير مقروء: لا يوجد رقم صالح في النص",
        "the amount is unreadable: the text holds no valid number",
    ),
    Reason(
        "OMNI-NRM-011",
        "العملة غير معروفة ولا توجد في جدول ISO 4217 المستخدم",
        "the currency is unknown and is not in the ISO 4217 table in use",
    ),
    Reason(
        "OMNI-NRM-012",
        "المبلغ بلا عملة معلنة، ولا سياسة تحدّد عملة افتراضية",
        "the amount carries no currency and no policy supplies a default",
    ),
    Reason(
        "OMNI-NRM-013",
        "النص لا يحمل تاريخًا يمكن قراءته",
        "the text holds no readable date",
    ),
    Reason(
        "OMNI-NRM-014",
        "التاريخ ملتبس: النص يحتمل قراءتين، ولم تُعلن سياسة ترتيب اليوم والشهر",
        "the date is ambiguous: the text allows two readings and no day-first policy was declared",
    ),
    Reason(
        "OMNI-NRM-015",
        "القيمة فارغة",
        "the value is empty",
    ),
    Reason(
        "OMNI-NRM-016",
        "نسبة غير صالحة: النسبة يجب أن تكون بين صفر و100",
        "invalid rate: a percentage must be between 0 and 100",
    ),
    Reason(
        "OMNI-NRM-018",
        "فاصل واحد وثلاثة أرقام بعده: يصلح فاصل آلاف ويصلح علامة عشرية، فالقيمة تحتاج تلميحًا",
        "one separator with three digits after it reads as thousands or as decimals; "
        "the value needs a declared hint",
    ),
    Reason(
        "OMNI-NRM-017",
        "دقة العملة غير معلنة في الجدول، فالمبلغ لا يُقرَّب",
        "the currency precision is not declared in the table, so the amount is not rounded",
    ),
)

REASONS: Final[dict[str, Reason]] = {item.code: item for item in _REASONS}


def reason(code: str) -> Reason:
    """Return one reason by code, or raise ``KeyError`` naming it."""
    found = REASONS.get(code)
    if found is None:
        raise KeyError(f"no normalization reason with code {code!r}")
    return found


def message_ar(code: str) -> str:
    """The Arabic sentence for one code."""
    return reason(code).message_ar
