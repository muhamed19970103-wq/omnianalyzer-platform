"""The rule that keeps an account code from being read as a number.

``0010`` and ``10`` are two different accounts, but both are integers, so a type-inference
pass that only asks "does this parse as a number?" merges them. This module holds the single
rule both inference paths use, so the loader and the streaming ingest cannot drift apart.

The rule
--------
A column is read as text when at least one of its values is a *zero-padded integer*: two or
more digits, all decimal digits, starting with a zero (ASCII ``0``, Arabic-Indic ``٠`` or
Extended Arabic-Indic ``۰``). Otherwise the column is typed as usual.

Consequences, on purpose:

* ``0010`` / ``0011`` / ``0100`` stay text, zeros intact.
* ``0010`` next to ``250`` stays text as a whole column: a number cannot hold the zero, and
  typing row by row would put two different codes in two different types.
* ``10`` / ``250`` stay integers, and ``0`` alone is the number zero, not a code.
* ``0.50`` is money, not a code: a decimal point means it was never an identifier.
* An amount written as ``0010`` with no decimal point is read as text. Write ``0010.00`` to
  keep it numeric.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any, Final

#: The zero of every digit system the locale layer folds: ASCII, Arabic-Indic, Persian.
ZERO_DIGITS: Final[frozenset[str]] = frozenset({"0", "\u0660", "\u06f0"})

#: A code needs a zero and at least one more digit: ``0`` alone is the number zero.
MIN_CODE_LENGTH: Final[int] = 2


def is_zero_padded_code(value: Any) -> bool:
    """Whether one cell is an integer written with a leading zero."""
    if value is None:
        return False
    text = str(value).strip()
    if len(text) < MIN_CODE_LENGTH or text[0] not in ZERO_DIGITS:
        return False
    return text.isdecimal()


def keeps_leading_zeros(values: Iterable[Any]) -> bool:
    """Whether a column must be read as text so its codes survive."""
    return any(is_zero_padded_code(value) for value in values)
