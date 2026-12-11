"""Numbers written the way the design writes them.

The design groups thousands with commas, keeps Latin digits inside an RTL cell,
shows an empty measure as a dash rather than a zero, and writes a negative
amount between parentheses in an accounting column. Digits are Latin everywhere
in the interface, footer included: Arabic-Indic numerals read as dots and
circles at footer size, and a five was read as a zero on a real screen.
"""

from __future__ import annotations

import math
from decimal import ROUND_HALF_UP, Decimal
from typing import Final

__all__ = ["DASH", "format_amount", "format_number", "format_percent"]

#: What a measure shows when nobody computed it: not a zero, a dash.
DASH: Final[str] = "\u2014"


def format_number(value: float | int | Decimal) -> str:
    """A number with grouped thousands, and no invented decimals.

    القيمة اللي ما اتحسبتش بتطلع شرطة (`—`) زي المبلغ، مش `nan` ولا `inf`:
    الكلمة دي بتتطبع في خانة رقمية والقارئ بيقراها رقم. والفحص قبل التحويل
    لـ`float`، لأن `float(Decimal("sNaN"))` بيرمي `ValueError`.
    """
    if isinstance(value, Decimal):
        if not value.is_finite():
            return DASH
        value = float(value)
    if isinstance(value, float):
        if not math.isfinite(value):
            return DASH
        if value.is_integer():
            return f"{int(value):,}"
        return f"{value:,}"
    return f"{value:,}"


def format_amount(
    value: float | int | Decimal,
    decimals: int = 2,
    *,
    parentheses: bool = True,
) -> str:
    """An amount in a money column: fixed decimals, negatives in brackets.

    The value stays a `Decimal` when it comes in as one: going through `float`
    loses the last piastre on a long amount, and this is the one function every
    money cell and every money sentence is supposed to share.
    """
    # القاعدة المكتوبة في `omni.branding.money` نص لفوق على الرقم العشري،
    # و`Decimal` في f-string بيتقرّب نص-لأقرب-زوجي (0.005 → 0.00) و`float`
    # بيتقرّب على تمثيله الثنائي. الاتنين بيخلّوا نفس المبلغ يطلع قرش مختلف
    # حسب ما الـparser رجّعه `float` ولا `Decimal`، فبنمرّ الكل على نفس القاعدة.
    number = value if isinstance(value, Decimal) else Decimal(str(value))
    if not number.is_finite():
        # NaN وsNaN و±Infinity: قيمة ما اتحسبتش. `quantize` على Infinity
        # والمقارنة على NaN بيرموا `InvalidOperation`، فخلية واحدة كانت بتكسر
        # الشاشة كلها. `DASH` بيقول «مافيش قيمة» من غير ما يطمّن بصفر.
        return DASH
    step = Decimal(1).scaleb(-decimals)
    body = f"{abs(number).quantize(step, rounding=ROUND_HALF_UP):,.{decimals}f}"
    if set(body) <= set("0.,"):
        # تقريب مبلغ سالب صغير بيطلع «-0.00»، وصفر بإشارة بيتقري غلط.
        return body
    if number < 0:
        return f"({body})" if parentheses else f"-{body}"
    return body


def format_percent(value: float, decimals: int = 1) -> str:
    """A percentage the way a delta line shows it: the size, without the sign.

    «nan%» مش نسبة: قيمة ما اتحسبتش بتطلع شرطة، زي المبلغ والعدد.
    """
    try:
        number = abs(float(value))
    except (TypeError, ValueError):
        return DASH
    if not math.isfinite(number):
        return DASH
    return f"{number:.{decimals}f}%"
