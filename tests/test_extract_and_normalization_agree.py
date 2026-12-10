"""The two amount readers must read the same text the same way.

``omni.extract.normalize.parse_amount`` reads amounts on the extraction path and
``omni.normalization.numbers.read_number`` reads them on the normalization path.
A page can travel either one, so a value that one reads and the other refuses
would reach the screen differently depending on which path the file took.
"""

from __future__ import annotations

import pytest

from omni.extract.normalize import parse_amount
from omni.normalization.numbers import read_number

SHAPES = [
    "12,345.67",
    "1.234,56",
    "١٢٬٣٤٥٫٦٧",
    "۱۲٬۳۴۵٫۶۷",
    "(١٬٢٣٤٫٥٦)",
    "\u200f١٢٬٣٤٥٫٦٧\u200f",
    "\u061c12,345.67\u061c",
    "١٢٬٣٤٥٫٦٧ ج.م",
]


@pytest.mark.parametrize("written", SHAPES)
def test_both_readers_read_the_same_amount(written: str) -> None:
    """Whatever the text is, the two readers land on one value."""
    read = read_number(written).value
    assert read is not None, f"the normalization reader refused {written!r}"
    assert parse_amount(written) == read
