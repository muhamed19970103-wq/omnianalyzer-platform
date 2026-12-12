"""Numbers written the way the design writes them.

The design groups thousands with commas, keeps Latin digits inside an RTL cell,
shows an empty measure as a dash rather than a zero, and writes a negative
amount between parentheses in an accounting column. Digits are Latin everywhere
in the interface, footer included: Arabic-Indic numerals read as dots and
circles at footer size, and a five was read as a zero on a real screen.

الشكل نفسه مش هنا: `omni.format.numbers.number_text` هي القاعدة الوحيدة
(فاصلة آلاف، خانتين للفلوس، ونظام أرقام واحد للبرنامج كله). الملف ده بيفضل
بأسماءه القديمة عشان الشاشة والجدول بينادوا عليها.
"""

from __future__ import annotations

from decimal import Decimal

from omni.format.numbers import DASH, LRM, money_places
from omni.format.numbers import number_text as _unified

__all__ = ["DASH", "format_amount", "format_number", "format_percent"]


def format_number(value: float | int | Decimal) -> str:
    """A number with grouped thousands, and no invented decimals."""
    return _unified(value, "number")


def format_amount(
    value: float | int | Decimal,
    decimals: int | None = None,
    *,
    parentheses: bool = False,
    unit: str = "",
) -> str:
    """An amount in a money column: fixed decimals, a minus sign on the left.

    Brackets are still available for a caller that asks for them, but they are
    not the default: in RTL a bracket reads as text around the number, and the
    rule for the program is `-100.00`, with the sign on the reading-left.

    The value stays a `Decimal` when it comes in as one: going through `float`
    loses the last piastre on a long amount, and this is the one function every
    money cell and every money sentence is supposed to share.
    """
    # ``decimals=None`` معناها «خانات العملة»: KWD تلاتة، JPY صفر. الخانتين
    # المحبوسين كانوا بيعرضوا 1234.567 دينار كويتي «1,234.57» على الشاشة
    # و«1,234.567» في الورد — نفس المبلغ برقمين.
    places = decimals if decimals is not None else money_places(unit)
    text = _unified(value, "money", places=places, unit=unit)
    # الإشارة ممكن تيجي بعد علامة الاتجاه (`\u200e-`)، والقوسين بيتحطوا حوالين
    # الرقم نفسه: `(100.00)` مش `(\u200e-100.00)`.
    sign = ""
    if text.startswith(LRM + "-"):
        sign, text = LRM + "-", text[len(LRM) + 1 :]
    elif text.startswith("-"):
        sign, text = "-", text[1:]
    if parentheses:
        return f"({text})" if sign else text
    return sign + text


def format_percent(value: float, decimals: int = 1) -> str:
    """A percentage the way a delta line shows it.

    **المدخل نسبة جاهزة، مش كسر:** `12.25` يعني ١٢٫٢٥٪، و`0.25` يعني ربع في
    المية (`0.3%`) مش ٢٥٪. اللي عنده كسر يضربه في ١٠٠ عند المستدعي.

    الإشارة هنا مش إشارة الرقم: الشيم ده بيرسم سطر فرق، و`kpi.py` بيرسم الاتجاه
    بسهم (▼ 18.9%) — لو مرّرنا `-18.9%` تحت السهم، القارئ هيقراها سالبين.
    فالـ`abs` مقصود. القاعدة (`number_text`) بتحتفظ بالإشارة: `-5` → `-5.0%`.

    «nan%» مش نسبة: قيمة ما اتحسبتش بتطلع شرطة. التحويل لـ`float` قبل النداء
    محتاج حارس، لأن `float(Decimal("sNaN"))` بيرمي `ValueError` قبل أي فحص.
    """
    try:
        number = float(value)
    except (TypeError, ValueError):
        return DASH
    # kpi.py بيرسم الاتجاه بـ▲/▼، فالإشارة هنا كانت هتتقرا مرتين.
    return _unified(abs(number), "percent", places=decimals)
