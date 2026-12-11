"""Money and rounding laws, in Decimal only.

Every amount in this package is a :class:`decimal.Decimal`. Floats are refused
at the door, because a float that reaches a tax recomputation turns a rounding
difference into a fake discrepancy.

A rounding law is a named, declared rule: the caller picks one by name, the
result records which law produced it, and a different law is never substituted
silently. The laws here are mechanics, not a jurisdiction's law; the
jurisdiction pack says which law applies and where that is sourced from.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from decimal import ROUND_DOWN, ROUND_HALF_EVEN, ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

__all__ = [
    "LAWS",
    "ZERO",
    "RoundingLaw",
    "as_decimal",
    "money",
    "round_by_law",
    "sum_money",
]

ZERO = Decimal("0")


class MoneyError(ValueError):
    """Raised when an amount is not a Decimal-shaped number."""


#: ثلاث خانات بعد الفاصلة = فاصل آلاف في كل كتابة تجمّع بالتلاتة.
GROUPING_DIGITS = 3


def _grouping_removed(text: str, *, field: str, original: str) -> str:
    """Take out thousands separators, and refuse a comma that is a decimal point.

    ``1,234.56`` and ``1,234`` group, so the comma goes. ``1500,00`` does not
    group: two digits after the comma is a decimal comma, the convention half
    the world writes amounts in. Stripping it there turns 1,500 into 150,000,
    silently. A string that carries an amount in another locale is refused; the
    caller passes a Decimal when it already knows the value.
    """
    if "," not in text:
        return text
    parts = text.split(",")
    if "." in parts[-1] or len(parts[-1]) == GROUPING_DIGITS:
        return "".join(parts)
    raise MoneyError(
        f"{field} has a comma where another locale writes the decimal point: {original!r}"
        " — pass a Decimal, or write the amount with a dot"
    )


def as_decimal(value: Any, *, field: str = "amount") -> Decimal:
    """Turn a stored amount into a Decimal, refusing floats.

    Floats are refused because ``0.1`` is not one tenth, and the difference
    shows up later as a penny that cannot be explained. Strings, ints and
    Decimals are accepted.
    """
    if isinstance(value, Decimal):
        return value
    if isinstance(value, bool):
        raise MoneyError(f"{field} is a boolean, not an amount")
    if isinstance(value, int):
        return Decimal(value)
    if isinstance(value, float):
        raise MoneyError(f"{field} is a float; pass a str or Decimal so the value is exact")
    if isinstance(value, str):
        text = value.strip().replace("\u066c", "")
        if not text:
            raise MoneyError(f"{field} is empty")
        text = _grouping_removed(text, field=field, original=value)
        try:
            return Decimal(text)
        except InvalidOperation as exc:
            raise MoneyError(f"{field} is not a number: {value!r}") from exc
    raise MoneyError(f"{field} has unsupported type {type(value).__name__}")


@dataclass(frozen=True)
class RoundingLaw:
    """A named way of rounding an amount to a number of places."""

    name: str
    mode: str
    description_ar: str
    description_en: str

    def apply(self, value: Decimal, places: int) -> Decimal:
        """Round ``value`` to ``places`` decimal places under this law."""
        quantum = Decimal(1).scaleb(-places)
        mode = {
            "half_up": ROUND_HALF_UP,
            "half_even": ROUND_HALF_EVEN,
            "down": ROUND_DOWN,
        }[self.mode]
        return value.quantize(quantum, rounding=mode)


LAWS: dict[str, RoundingLaw] = {
    "half_up": RoundingLaw(
        name="half_up",
        mode="half_up",
        description_ar="التقريب للنصف لأعلى: 0.125 تصبح 0.13",
        description_en="Half away from zero: 0.125 becomes 0.13",
    ),
    "half_even": RoundingLaw(
        name="half_even",
        mode="half_even",
        description_ar="تقريب البنك للنصف الزوجي: 0.125 تصبح 0.12 و0.135 تصبح 0.14",
        description_en="Banker's rounding: 0.125 becomes 0.12, 0.135 becomes 0.14",
    ),
    "down": RoundingLaw(
        name="down",
        mode="down",
        description_ar="القطع لأسفل: 0.129 تصبح 0.12",
        description_en="Truncation: 0.129 becomes 0.12",
    ),
}


def round_by_law(value: Decimal, law: str = "half_up", *, places: int = 2) -> Decimal:
    """Round ``value`` under the named law, refusing an unknown law name."""
    if law not in LAWS:
        raise MoneyError(f"unknown rounding law {law!r}; known laws: {sorted(LAWS)}")
    return LAWS[law].apply(value, places)


def money(value: Any, *, places: int = 2, law: str = "half_up") -> Decimal:
    """Read an amount and round it to ``places`` under ``law``."""
    return round_by_law(as_decimal(value), law, places=places)


def sum_money(values: Iterable[Any], *, field: str = "amount") -> Decimal:
    """Add amounts exactly, refusing floats."""
    total = ZERO
    for index, value in enumerate(values):
        total += as_decimal(value, field=f"{field}[{index}]")
    return total
