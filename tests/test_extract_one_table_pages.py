"""A page holding one big table must be reported as one table, not as its slices.

The AIAG constant sheets in `spc-mit-2-810-control-chart-constants.pdf` are single
tables of twenty odd rows. On the shipped library the finder reported them as two
objects each, and the rule grid that would have covered both was refused because it
touched the other box: the page came back as two grids of seventeen and five rows.

The assertions here are about the meaning, not the exact shape. Pinning `(23, 7)` would
break on any legitimate change to column detection, while the thing that was wrong was
never the number of columns: it was that one table had been cut in two. So the test asks
that the page still has a table of at least six columns and twenty rows, and that the
page has not fragmented into more than two grids.
"""

from __future__ import annotations

import re
from pathlib import Path

import pymupdf
import pytest

from omni.extract import ExtractOptions, extract_document

MIT = (
    Path(__file__).parent.parent / "docs" / "sources" / "spc-mit-2-810-control-chart-constants.pdf"
)
DECIMAL = re.compile(r"\d+\.\d{3,5}")


def _words(number: int) -> list[str]:
    return [word[4] for word in pymupdf.open(MIT)[number].get_text("words")]


@pytest.fixture(scope="module")
def mit_tables() -> list:
    return list(extract_document(MIT, ExtractOptions(ocr=False)).report.tables)


@pytest.mark.parametrize("number", [0, 1])
def test_the_mit_page_holds_its_table(number: int) -> None:
    """Before the detector is judged, the page must hold the constants it is about."""
    words = _words(number)
    assert {"AIAG", "Divisors", "Control"} <= set(words), f"page {number} is not the sheet"
    decimals = [word for word in words if DECIMAL.fullmatch(word)]
    assert len(decimals) >= 40, (
        f"page {number} holds {len(decimals)} constant values, expected a full sheet"
    )
    assert "1.128" in words, f"page {number} is missing the d2 value for n=2"


@pytest.mark.parametrize("number", [0, 1])
def test_the_mit_page_is_one_table_not_five(number: int, mit_tables: list) -> None:
    """One table of twenty odd rows, not a big grid and a small one beside it."""
    on_page = [table for table in mit_tables if table.page == number]
    assert on_page, f"page {number} reported no table at all"
    assert len(on_page) <= 2, (
        f"page {number} fragmented into {len(on_page)} grids: {[(t.rows, t.columns) for t in on_page]}"
    )
    largest = max(on_page, key=lambda table: table.rows)
    assert largest.columns >= 6, f"the sheet has six columns or more, got {largest.columns}"
    assert largest.rows >= 20, (
        f"the sheet has twenty odd constant rows, got {largest.rows}: "
        f"{[(t.rows, t.columns) for t in on_page]}"
    )
    cells = {" ".join(cell.split()) for row in largest.cells for cell in row}
    assert "1.128" in cells, f"the first constant row is missing from the grid: {sorted(cells)[:8]}"
