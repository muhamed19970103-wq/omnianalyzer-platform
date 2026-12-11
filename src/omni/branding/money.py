"""فلوس ولا لأ: القاعدة اللي بتعرف الرقم المالي، والاسم القديم لصيغة الرقم.

شكل الرقم نفسه مش هنا: `omni.format.numbers.number_text` هو المكان الوحيد
اللي بيكتب رقم في البرنامج كله (خانتين للفلوس، فاصلة آلاف، ونظام أرقام
واحد). الملف ده بيفضل فيه سؤال واحد: الرقم ده فلوس؟ عشان الدقة تتحدد.
"""

from __future__ import annotations

from typing import Any, Final

from omni.format.numbers import number_text as _unified

__all__ = ["MONEY_UNITS", "MONEY_WORDS", "is_money", "number_text", "without_negative_zero"]


#: الوحدات اللي الرقم جنبها فلوس.
MONEY_UNITS: Final[frozenset[str]] = frozenset(
    {
        "جنيه",
        "ريال",
        "دولار",
        "درهم",
        "دينار",
        "يورو",
        "ج.م",
        "ر.س",
        "EGP",
        "SAR",
        "USD",
        "AED",
        "EUR",
        # عملات الخليج والعالم العربي اللي بيشتغل بيها المكتب: الدينار الكويتي
        # والبحريني والعماني تلات خانات، والين صفر، ومين ما يعرفهمش بيعرضهم
        # كأرقام عادية (بلا خانتين ولا فاصل آلاف).
        "KWD",
        "BHD",
        "OMR",
        "JOD",
        "TND",
        "LYD",
        "IQD",
        "QAR",
        "MAD",
        "DZD",
        "YER",
        "SYP",
        "LBP",
        "SDG",
        "JPY",
    }
)

#: كلمات في اسم العمود بتقول إن الرقم فلوس، حتى لو الخانة ملهاش وحدة.
MONEY_WORDS: Final[tuple[str, ...]] = (
    "مبلغ",
    "مبالغ",
    "سعر",
    "قيمة",
    "إجمالي",
    "اجمالي",
    "تكلفة",
    "رصيد",
    "مدين",
    "دائن",
    "صافي",
    "خصم",
    "ضريبة",
    "amount",
    "price",
    "total",
    "cost",
    "debit",
    "credit",
    "balance",
    "vat",
    "tax",
)


def is_money(unit: str = "", column: str = "") -> bool:
    """الرقم فلوس؟ إما الوحدة عملة، أو اسم العمود بيقول كده."""
    if unit.strip() in MONEY_UNITS:
        return True
    name = column.strip().lower()
    return any(word in name for word in MONEY_WORDS)


def without_negative_zero(text: str) -> str:
    """«-0.00» مش رقم: صفر بإشارة سالبة بيتقري غلط في عمود فلوس.

    مبلغ -0.004 بيتقرّب لخانتين فبيطلع `-0.00`. اللي بيقرا الشاشة بيشوف إشارة
    سالبة على صفر، وده بيوحي بفرق مش موجود؛ والشاشة بقت تقول `0.00`.
    """
    body = text.lstrip("-\u200e")
    if body and set(body) <= set("0.,"):
        return body
    return text


def money_text(
    value: Any,
    unit: str = "",
    column: str = "",
    *,
    min_places: int = 0,
    places: int | None = None,
) -> str:
    """رقم بصيغة البرنامج: القاعدة الوحيدة في `omni.format.numbers`.

    الاسم هنا `money_text` مش `number_text`: الاسم القديم كان بيلبس على دالة
    الوحدة اللي في `omni.format.numbers`، وأي ملف يستورد الاتنين كان بياخد
    التانية بهدوء ويفقد الخانتين العشريتين. الاسم القديم فاضل تحت كـalias.
    """
    return _unified(
        value,
        "money" if is_money(unit, column) else "number",
        unit=unit,
        column=column,
        min_places=min_places,
        places=places,
    )


#: الاسم القديم. بينادي نفس الدالة، ومحفوظ عشان الاستيرادات اللي لسه عليه
#: ما تتكسرش؛ الجديد `money_text`.
number_text = money_text  # deprecated: use money_text
