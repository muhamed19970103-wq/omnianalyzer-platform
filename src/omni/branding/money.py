"""قاعدة واحدة لصيغة الرقم في البرنامج كله.

الفلوس بخانتين عشريتين، وأي وحدة تانية بفاصلة آلاف ولحد ست خانات مع حذف
الأصفار الزايدة من الآخر: 0.003785412 تظهر 0.003785، مش 0.00.

المكان ده هو المصدر الوحيد للقاعدة: الشاشة، والجدول، والكروت، وتقرير وورد،
وصفحة HTML كلهم بيقروا منها، فمستحيل رقم يظهر بشكل في مكان وبشكل تاني في
مكان تاني.
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any, Final

__all__ = ["MONEY_UNITS", "MONEY_WORDS", "is_money", "number_text"]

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


def is_money(unit: str = "", column: str = "") -> bool:
    """الرقم فلوس؟ إما الوحدة عملة، أو اسم العمود بيقول كده."""
    if unit.strip() in MONEY_UNITS:
        return True
    name = column.strip().lower()
    return any(word in name for word in MONEY_WORDS)


def number_text(value: Any, unit: str = "", column: str = "") -> str:
    """رقم بصيغة البرنامج: فاصلة آلاف دايماً، والدقة على حسب الوحدة."""
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return str(value)
    if is_money(unit, column):
        return f"{number:,.2f}"
    text = f"{number:,.{_LEAST_DECIMALS}f}"
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text or "0"
