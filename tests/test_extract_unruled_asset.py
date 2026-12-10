"""Tables with no vertical rules, from real files on disk.

Both documents are shipped assets or repository sources, not pages the test draws. A
page drawn at test time depends on the fonts of the machine running it, and a document
that is missing its own text proves nothing about the detector: the earlier corpus
fixture drew Arabic through a Latin face and wrote no glyphs at all.

Each test first checks that the page holds the table it is about, then asks the
detector. A detector that returns nothing is only a failure when the table is really
there.
"""

from __future__ import annotations

from pathlib import Path

import pymupdf
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

from omni.extract import ExtractOptions, extract_document

HERE = Path(__file__).parent
UNRULED = HERE / "assets" / "unruled_table.pdf"
SHEWHART = HERE.parent / "docs" / "sources" / "spc-cran-sixsigma-shewhart-constants.pdf"

SHEWHART_HEADER = {"n", "d2", "d3", "c4", "A2", "D3", "D4", "B3", "B4"}


def _page_words(path: Path) -> list[str]:
    return [word[4] for word in pymupdf.open(path)[0].get_text("words")]


def _tables(path: Path) -> list:
    result = extract_document(path, ExtractOptions(ocr=False))
    return result.report.tables


def test_the_unruled_asset_holds_its_table() -> None:
    """The page must hold the three columns before the detector is blamed for missing them."""
    words = _page_words(UNRULED)
    assert {"Region", "Units", "Revenue"} <= set(words), f"header missing: {words}"
    assert {"Cairo", "Giza", "Alex"} <= set(words), f"rows missing: {words}"
    assert {"14400.00", "9600.00", "5400.00"} <= set(words), f"values missing: {words}"
    assert pymupdf.open(UNRULED)[0].get_drawings() == [], "the fixture must have no rules"


def test_unruled_table_is_detected_without_rules() -> None:
    """A table drawn with spacing alone is still a table."""
    tables = _tables(UNRULED)
    assert len(tables) == 1, f"expected one table, got {[(t.rows, t.columns) for t in tables]}"
    table = tables[0]
    assert table.columns == 3, f"three columns by eye, got {table.columns}"
    assert table.rows >= 4, f"a header and three rows, got {table.rows} rows"
    rows = [[" ".join(cell.split()) for cell in row] for row in table.cells]
    assert ["Cairo", "120", "14400.00"] in rows, f"Cairo's row is missing: {rows}"
    assert table.ruled is False, "nothing was ruled on this page"


def test_the_shewhart_page_holds_its_table() -> None:
    """Nine numeric columns, checked against the words before the detector is asked."""
    words = _page_words(SHEWHART)
    missing = SHEWHART_HEADER - set(words)
    assert not missing, f"header columns missing from the page: {sorted(missing)}"
    assert "1.1284" in words, "the first constant is missing"
    assert "3.9306" in words, "the last constant is missing"


def test_shewhart_constants_table_is_detected() -> None:
    """The page the shipped finder returned nothing for: nine columns, twenty five rows."""
    tables = _tables(SHEWHART)
    assert len(tables) == 1, f"expected one table, got {[(t.rows, t.columns) for t in tables]}"
    table = tables[0]
    assert table.columns >= 8, f"nine columns by eye, got {table.columns}"
    assert table.rows >= 25, f"twenty five constants by eye, got {table.rows} rows"
    cells = {" ".join(cell.split()) for row in table.cells for cell in row}
    assert "1.1284" in cells, "the first row's d2 value is missing from the grid"


def _numbered_list(path: Path) -> Path:
    sheet = canvas.Canvas(str(path), pagesize=A4)
    sheet.setFont("Helvetica", 10)
    y = A4[1] - 100
    for index, item in enumerate(
        [
            "Open the ledger",
            "Post the opening balance",
            "Reconcile the bank account",
            "File the quarterly return",
            "Archive the supporting documents",
            "Notify the auditor",
            "Close the period",
            "Export the trial balance",
        ],
        start=1,
    ):
        sheet.drawString(72, y, f"{index}.")
        sheet.drawString(100, y, item)
        y -= 16
    sheet.save()
    return path


def _prose_with_fixed_margin(path: Path) -> Path:
    sheet = canvas.Canvas(str(path), pagesize=A4)
    sheet.setFont("Helvetica", 10)
    y = A4[1] - 100
    for index in range(18):
        sheet.drawString(72, y, f"Article {index + 1} the taxable person shall keep regular books")
        y -= 14
    sheet.save()
    return path


def test_a_numbered_list_is_not_a_table(tmp_path: Path) -> None:
    """Two columns of geometry, but the right column is a sentence, not a value.

    A wrong table is worse than a missing one: a missing table reads as "no table on
    this page" and can be worked around, while an invented one puts wrong rows into a
    report that nobody can tell apart from the right ones.
    """
    path = _numbered_list(tmp_path / "numbered_list.pdf")
    tables = _tables(path)
    assert not tables, f"a numbered list is not a table: {[(t.rows, t.columns) for t in tables]}"


def test_prose_with_a_fixed_left_margin_is_not_a_table(tmp_path: Path) -> None:
    """Every line starts at the same x. That alone is not a column."""
    path = _prose_with_fixed_margin(tmp_path / "prose.pdf")
    tables = _tables(path)
    assert not tables, f"prose is not a table: {[(t.rows, t.columns) for t in tables]}"
