"""Layer 1: the typed value model.

A value is never a bare Python object in OmniAnalyzer. Money carries its currency
and rounding rule, a quantity carries its unit and dimension, a date carries its
calendar and timezone, and text carries its language and script. The type is what
makes a number mean something.
"""

from __future__ import annotations

from omni.values.money import Currency, Money, RoundingMode
from omni.values.quantity import Dimension, Quantity, Unit, UnknownUnitError
from omni.values.temporal import Calendar, CalendarDate, HijriConversion, TimestampValue
from omni.values.text import DigitSystem, Script, TextValue, arabic_match_key, fold_digits

__all__ = [
    "Calendar",
    "CalendarDate",
    "Currency",
    "DigitSystem",
    "Dimension",
    "HijriConversion",
    "Money",
    "Quantity",
    "RoundingMode",
    "Script",
    "TextValue",
    "TimestampValue",
    "Unit",
    "UnknownUnitError",
    "arabic_match_key",
    "fold_digits",
]
