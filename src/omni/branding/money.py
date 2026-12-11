"""قاعدة واحدة لصيغة الرقم في البرنامج كله.

الفلوس بخانتين عشريتين. وأي وحدة تانية بخانتين كمان، **إلا** لو الخانتين
هيخسروا أكتر من ١٪ من قيمة الرقم: ساعتها بياخد خانات لحد ستة (بحذف الأصفار
الزايدة). يعني 5.333333 تظهر 5.33، و0.125 تظهر 0.125، و0.003785412 تظهر
0.003785، و12.5 تظهر 12.50. الأعداد الصحيحة بتفضل بلا خانات: العدد 3 يظهر 3.

السبب: الست خانات كانت رد فعل على عمود كثافة ظهر 0.00، وكانت بتخلّي كل متوسط
في التقرير يطلع 5.333333. الخانتين بيمنعوا الأول (بالاستثناء) والتاني (بالأصل).

المكان ده هو المصدر الوحيد للقاعدة: الشاشة، والجدول، والكروت، وتقرير وورد،
وصفحة HTML كلهم بيقروا منها، فمستحيل رقم يظهر بشكل في مكان وبشكل تاني في
مكان تاني.
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any, Final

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

#: أقصى عدد خانات عشرية لغير الفلوس.
_LEAST_DECIMALS: Final[int] = 6

#: الخانتين اللي بتبدأ بيهم كل الأرقام غير المالية.
_TWO_DECIMALS: Final[int] = 2

#: أقصى نسبة من قيمة الرقم مسموح تخسرها عشان تقرّب لخانتين (١٪).
_MAX_LOSS: Final[Decimal] = Decimal("0.01")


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


def number_text(value: Any, unit: str = "", column: str = "") -> str:
    """رقم بصيغة البرنامج: فاصلة آلاف دايماً، والدقة على حسب الوحدة."""
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return str(value)
    if is_money(unit, column):
        return without_negative_zero(f"{number:,.2f}")
    if number == number.to_integral_value():
        # العدد الصحيح بيفضل عدد: «عدد القيم 3» مش «3.00».
        return f"{number:,.0f}"
    places = _places_for(number)
    text = f"{_rounded(number, places):,.{places}f}"
    if places > _TWO_DECIMALS and "." in text:
        text = text.rstrip("0").rstrip(".")
    return without_negative_zero(text) or "0"


def _rounded(number: Decimal, places: int) -> Decimal:
    """تقريب النص والعرض بنفس القاعدة، وإلا الرقم المعروض يختلف عن المقيس."""
    return number.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)


def _places_for(number: Decimal) -> int:
    """كام خانة عشرية يستحق الرقم.

    خانتين، إلا لو هما هيخسروا أكتر من ١٪ من قيمة الرقم: ساعتها ست خانات
    (بحذف الأصفار الزايدة). 0.125 بتخسر ٤٪ فبتاخد ست، و5.333333 بتخسر ٠٫٠٦٪
    فبتفضل خانتين.
    """
    two = _rounded(number, _TWO_DECIMALS)
    if number == 0 or abs(number - two) / abs(number) <= _MAX_LOSS:
        return _TWO_DECIMALS
    return _LEAST_DECIMALS
