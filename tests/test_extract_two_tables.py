"""Two ruled tables on one page are two tables, not one grid holding both."""

from __future__ import annotations

from pathlib import Path

import pytest
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas
from reportlab.platypus import Table, TableStyle

from omni.extract import ExtractOptions, extract_document

HEADER = ["Description", "Qty", "Unit", "Amount"]
FIRST = [["Paper A4", "2", "100.00", "200.00"], ["Toner black", "1", "120.00", "120.00"]]
SECOND = [["Stapler", "4", "10.00", "40.00"], ["Files box", "3", "25.00", "75.00"]]


def _grid(rows: list[list[str]]) -> Table:
    table = Table(rows, colWidths=[200, 50, 80, 90])
    table.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.6, colors.black)]))
    return table


def _draw(sheet: canvas.Canvas, flowable: Table, x: float, y: float) -> None:
    _width, height = flowable.wrapOn(sheet, 500, 700)
    flowable.drawOn(sheet, x, y - height)


@pytest.fixture(scope="module")
def two_tables(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Two ruled tables, one above the other, sharing the same column widths."""
    path = tmp_path_factory.mktemp("two") / "two_tables.pdf"
    sheet = canvas.Canvas(str(path), pagesize=A4)
    height = A4[1]
    _draw(sheet, _grid([HEADER, *FIRST]), 40, height - 80)
    _draw(sheet, _grid([HEADER, *SECOND]), 40, height - 230)
    sheet.showPage()
    sheet.save()
    return path


def test_each_table_holds_only_its_own_rows(two_tables: Path) -> None:
    """The lower table's rules used to end up in the upper table's grid.

    `grid_from_rules` reads every rule crossing the box on its own axis, and on a
    page with two ruled tables the second table's horizontals pass its span test.
    Both tables then came back as the same 7x4 grid holding all fourteen rows -
    measured before the guard, and the reason the grid is now refused when it
    covers another table the finder reported.
    """
    result = extract_document(two_tables, ExtractOptions(ocr=False))
    tables = result.report.tables
    assert len(tables) == 2, f"expected the two tables the finder sees, got {len(tables)}"
    shapes = [(table.rows, table.columns) for table in tables]
    assert shapes == [(3, 4), (3, 4)], f"each table is a header and its own two rows: {shapes}"
    first = [cell for row in tables[0].cells for cell in row]
    second = [cell for row in tables[1].cells for cell in row]
    assert "Paper A4" in first
    assert "Paper A4" not in second
    assert "Stapler" in second
    assert "Stapler" not in first
