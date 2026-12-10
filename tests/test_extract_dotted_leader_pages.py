"""Pages that look like tables to a corridor test but are not tables.

`nist-sp811-2008.pdf` holds a contents page and three conversion tables set with dotted
leaders. The leaders are word gaps at a fixed x on every line, so a page measured only
by its blank vertical corridors reads as a grid, and the text strategy returns one: the
contents page came back 55x3 and the conversion pages split a single cell into
`'Multipl' | 'y by'` and `'............'`.

A grid like that is worse than no grid. "No table on this page" is visible to a reader
and can be worked around; a table of shredded cells lands in a report and cannot be told
apart from a correct one. The detector refuses a retry whose cells are a tenth dotted
leaders, and these four pages are the reason the threshold exists.

These are regression tests, not reproduction tests: the line based finder returned
nothing here before the retry existed too, so they pass on both sides of the change.
"""

from __future__ import annotations

import re
from pathlib import Path

import pymupdf
import pytest

from omni.extract import ExtractOptions, extract_document

SOURCE = Path(__file__).parent.parent / "docs" / "sources" / "nist-sp811-2008.pdf"
SHEWHART = (
    Path(__file__).parent.parent / "docs" / "sources" / "spc-cran-sixsigma-shewhart-constants.pdf"
)

LEADER = re.compile(r"\.{4,}")
LEADER_PAGES = (10, 69, 74, 78)


def _dotted_leader_share(page: pymupdf.Page) -> float:
    """The share of the page's cells that carry a dotted leader."""
    cells = [
        cell.strip()
        for table in page.find_tables(strategy="text").tables
        for row in table.extract()
        for cell in row
        if cell and cell.strip()
    ]
    if not cells:
        return 0.0
    return sum(1 for cell in cells if LEADER.search(cell)) / len(cells)


@pytest.mark.parametrize("number", LEADER_PAGES)
def test_the_page_really_is_set_with_dotted_leaders(number: int) -> None:
    """The page must hold leaders before the detector is blamed for refusing it."""
    page = pymupdf.open(SOURCE)[number]
    share = _dotted_leader_share(page)
    assert share > 0.3, f"page {number} has {share:.2f} dotted-leader cells, not a leaders page"


@pytest.fixture(scope="module")
def nist_tables() -> list:
    """One extraction of the ninety page source, shared by the four page checks."""
    return list(extract_document(SOURCE, ExtractOptions(ocr=False)).report.tables)


@pytest.mark.slow
@pytest.mark.parametrize("number", LEADER_PAGES)
def test_dotted_leader_page_is_not_reported_as_a_table(number: int, nist_tables: list) -> None:
    """A contents page and dotted-leader conversions are lists, not tables."""
    on_page = [table for table in nist_tables if table.page == number]
    assert not on_page, (
        f"page {number} reported {[(t.rows, t.columns) for t in on_page]} from a page whose "
        "cells are dotted leaders"
    )


def test_shewhart_grid_may_hold_fewer_columns_than_the_corridors() -> None:
    """Ten corridors, nine columns: the finder merges the row index into `n`.

    This is why the retry is not refused when the grid has fewer columns than the
    corridors describe. Holding it to equality would throw away the one table on this
    page, which is exactly the page the retry exists for.
    """
    from omni.extract.tables import _measure_columns

    page = pymupdf.open(SHEWHART)[0]
    measured = _measure_columns(page)
    assert measured["columns"] == 10, (
        f"corridors separate ten columns, measured {measured['columns']}"
    )
    result = extract_document(SHEWHART, ExtractOptions(ocr=False))
    assert len(result.report.tables) == 1, f"one table on this page: {len(result.report.tables)}"
    assert result.report.tables[0].columns == 9, "the finder returns nine columns for ten corridors"
