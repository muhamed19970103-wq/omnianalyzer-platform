"""Numbers written the way the design writes them.

The design groups thousands with commas, keeps Latin digits inside an RTL cell,
shows an empty measure as a dash rather than a zero, and writes a negative
amount between parentheses in an accounting column. The footer is the one place
that speaks Arabic-Indic numerals, which is what the design shows there.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Final

from omni.viz.shaping import arabic_digits

__all__ = ["DASH", "arabic", "format_amount", "format_number", "format_percent"]

#: What a measure shows when nobody computed it: not a zero, a dash.
DASH: Final[str] = "\u2014"


def format_number(value: float | int | Decimal) -> str:
    """A number with grouped thousands, and no invented decimals."""
    if isinstance(value, Decimal):
        value = float(value)
    if isinstance(value, float):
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
    number = value if isinstance(value, Decimal) else float(value)
    body = f"{abs(number):,.{decimals}f}"
    if number < 0:
        return f"({body})" if parentheses else f"-{body}"
    return body


def format_percent(value: float, decimals: int = 1) -> str:
    """A percentage the way a delta line shows it: the size, without the sign."""
    return f"{abs(float(value)):.{decimals}f}%"


def arabic(text: str) -> str:
    """The same text with its digits in Arabic-Indic form, as the footer shows."""
    return arabic_digits(text)
