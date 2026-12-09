"""Unit-aware arithmetic.

A quantity is a Decimal and a unit. Adding or comparing two quantities requires
the same dimension, and a mismatch is refused with both units named rather than
converted by a guessed factor. Multiplication and division by a plain number
keep the unit; multiplying two quantities is refused because the result's unit
would have to be invented.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from omni.engineering.units import UnitError, UnitTable

__all__ = ["CalcError", "Quantity"]


class CalcError(ValueError):
    """Raised when an operation does not make dimensional sense."""


def _number(value: object, name: str) -> Decimal:
    """Read a plain number, refusing a float because it is not exact."""
    if isinstance(value, Decimal):
        return value
    if isinstance(value, float):
        raise CalcError(f"a float {name} is refused; pass a str or Decimal")
    return Decimal(str(value))


@dataclass(frozen=True)
class Quantity:
    """A Decimal amount with a unit."""

    value: Decimal
    unit: str

    def __post_init__(self) -> None:
        """Refuse a float amount before it can leak into arithmetic."""
        # Annotations are not enforced at runtime, so a caller can still hand
        # over a float; it is refused here rather than carried into arithmetic.
        if isinstance(self.value, float):  # type: ignore[unreachable]
            raise CalcError("a float quantity is refused; pass a Decimal")

    def to_dict(self) -> dict[str, Any]:
        """Canonical, JSON-safe form."""
        return {"value": str(self.value), "unit": self.unit}

    def convert(self, table: UnitTable, unit: str) -> Quantity:
        """The same quantity expressed in another unit."""
        return Quantity(table.convert(self.value, self.unit, unit), unit)

    def _same_dimension(self, table: UnitTable, other: Quantity) -> Decimal:
        if self.unit == other.unit:
            return other.value
        try:
            return table.convert(other.value, other.unit, self.unit)
        except UnitError as exc:
            raise CalcError(f"cannot combine {self.unit} with {other.unit}: {exc}") from exc

    def add(self, table: UnitTable, other: Quantity) -> Quantity:
        """Sum two quantities of the same dimension, in this quantity's unit."""
        return Quantity(self.value + self._same_dimension(table, other), self.unit)

    def subtract(self, table: UnitTable, other: Quantity) -> Quantity:
        """Difference of two quantities of the same dimension."""
        return Quantity(self.value - self._same_dimension(table, other), self.unit)

    def scale(self, factor: object) -> Quantity:
        """Multiply by a plain number, keeping the unit."""
        return Quantity(self.value * _number(factor, "factor"), self.unit)

    def divide_by(self, divisor: object) -> Quantity:
        """Divide by a plain number, keeping the unit; zero is refused."""
        value = _number(divisor, "divisor")
        if value == Decimal("0"):
            raise CalcError("division by zero is refused")
        return Quantity(self.value / value, self.unit)

    def ratio(self, table: UnitTable, other: Quantity) -> Decimal:
        """This quantity divided by another of the same dimension, as a plain number."""
        other_value = self._same_dimension(table, other)
        if other_value == Decimal("0"):
            raise CalcError("ratio against a zero quantity is refused")
        return self.value / other_value

    def compare(self, table: UnitTable, other: Quantity) -> int:
        """Return -1, 0 or 1 comparing two quantities of the same dimension."""
        other_value = self._same_dimension(table, other)
        if self.value < other_value:
            return -1
        return 1 if self.value > other_value else 0
