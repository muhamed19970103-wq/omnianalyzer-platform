"""The bridge between a computed number and a drawn one.

A chart must plot the number the engine computed, not a copy that drifted. The
bridge keeps the engine's ``Decimal`` and hands the renderer the same value, so a
test can compare the two strings and fail when they part.
"""

from __future__ import annotations

from decimal import Decimal

from omni.values.money import Money

__all__ = ["measured_number"]


def measured_number(value: Decimal | Money | int | float) -> Decimal:
    """Return the exact decimal a chart will plot, refusing a silent float."""
    if isinstance(value, Money):
        return value.amount
    if isinstance(value, Decimal):
        return value
    if isinstance(value, int):
        return Decimal(value)
    if isinstance(value, float):
        raise TypeError("a chart plots engine decimals; a float has already lost precision")
    raise TypeError(f"cannot plot {type(value).__name__}")
