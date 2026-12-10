"""A date whose written year cannot exist is read from the other order.

Measured on page 4 of ``docs/sources/eg-income-tax-law-151-2026-ar.pdf``: the
text layer writes the year 2026 as ``٦٢٠٢``, because the file lays its digits out
in visual order. Read as written that is the year 6202, and the extraction path
handed it over as a date with a year nobody can act on. The year is evidence
about the order, so the mirror is read when the written year is impossible, and
nothing is returned when both readings are impossible.
"""

from __future__ import annotations

import pytest

from omni.extract.documents import extract_fields
from omni.extract.models import BBox, TextLine
from omni.extract.normalize import PLAUSIBLE_YEARS, parse_date_iso


def _line(text: str) -> TextLine:
    return TextLine(text=text, bbox=BBox(x0=10, y0=20, x1=500, y1=40), page=1)


@pytest.mark.parametrize(
    ("written", "expected"),
    [
        ("٦٢٠٢/١٠/٣١", "2026-10-31"),  # visual order, year-first
        ("١٣/١٠/٦٢٠٢", "2026-10-13"),  # visual order, day-first
        ("6202-10-31", "2026-10-31"),  # already folded to ASCII
        ("2026/10/31", "2026-10-31"),  # a normal date is untouched
        ("9999/01/01", None),  # impossible both ways: no date, not a guess
        ("6202/10/31", None),  # only the mirror may be used, never both at once
    ],
)
def test_a_date_is_read_from_the_order_its_year_allows(written: str, expected: str | None) -> None:
    """The plausible year decides the order; no plausible year means no date."""
    if written == "6202/10/31":
        assert parse_date_iso(written, allow_reversal=False) is None
        assert parse_date_iso(written) == "2026-10-31"
        return
    assert parse_date_iso(written) == expected


def test_the_plausible_range_is_a_constant_and_not_a_magic_number() -> None:
    """The range is stated once so a reader can disagree with it in one place."""
    low, high = PLAUSIBLE_YEARS
    assert low == 1900
    assert high == 2100


def test_a_reversed_date_reaches_the_report_flagged_for_review() -> None:
    """The value is kept, the confidence is zero, and the note says what happened."""
    values = extract_fields([_line("التاريخ: ١٣/١٠/٦٢٠٢")], ["date"], ocr=True)
    date = next(value for value in values if value.field == "date")
    assert date.value == "2026-10-13"
    assert date.confidence == 0.0
    assert "visual order" in date.note
    assert "6202" in date.note


def test_a_plausible_date_is_not_flagged() -> None:
    """An ordinary date keeps its confidence and gets no reversal note."""
    values = extract_fields([_line("التاريخ: 2026/10/13")], ["date"], ocr=True)
    date = next(value for value in values if value.field == "date")
    assert date.value == "2026-10-13"
    assert date.confidence > 0.0
    assert "visual order" not in date.note
