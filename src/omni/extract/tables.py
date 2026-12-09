"""Table detection: ruled, unruled, nested, and stitched across pages.

Detection is delegated to PyMuPDF's table finder, which implements both the line
based and the text alignment based strategy. What this module adds is what the
finder does not answer: whether a table was ruled or inferred, whether one table
sits inside another, and whether two tables on consecutive pages are really one
table that continues.
"""

from __future__ import annotations

from typing import Any

import pymupdf

from omni.core.exceptions import OmniError
from omni.extract.models import BBox, TableGrid
from omni.extract.normalize import normalize_text

MIN_RULE_COUNT = 4
MIN_CELLS_FOR_CONFIDENCE = 4


class TableDetectionError(OmniError):
    """Raised when table detection fails on a page."""

    def __init__(
        self, message: str, *, code: str = "OMNI-EXT-020", context: dict[str, Any] | None = None
    ) -> None:
        """Build the error with a taxonomy code and a context mapping."""
        super().__init__(message, code=code, context=context or {})


def _clean_cell(value: Any) -> str:
    if value is None:
        return ""
    return " ".join(str(value).split())


def _rule_count(page: pymupdf.Page, box: BBox) -> int:
    """How many drawn lines or rectangles intersect the table box."""
    count = 0
    try:
        drawings = page.get_drawings()
    except Exception:
        return 0
    for drawing in drawings:
        rect = drawing.get("rect")
        if rect is None:
            continue
        drawn = BBox.from_seq((rect.x0, rect.y0, rect.x1, rect.y1))
        # A rule is a line: its own area is zero, so overlap ratios are useless
        # here. Any positive intersection with the table box counts.
        if drawn.x0 <= box.x1 and drawn.x1 >= box.x0 and drawn.y0 <= box.y1 and drawn.y1 >= box.y0:
            count += 1
    return count


def _confidence(cells: list[list[str]], ruled: bool) -> float:
    filled = sum(1 for row in cells for cell in row if cell.strip())
    total = sum(len(row) for row in cells) or 1
    fill_ratio = filled / total
    base = 0.99 if ruled else 0.86
    if filled < MIN_CELLS_FOR_CONFIDENCE:
        base -= 0.15
    return max(0.1, min(0.99, base * (0.6 + 0.4 * fill_ratio)))


def detect_page_tables(page: pymupdf.Page, number: int) -> list[TableGrid]:
    """Every table the finder sees on one page."""
    try:
        finder = page.find_tables()
    except Exception as exc:
        raise TableDetectionError(
            "table detection failed on this page",
            code="OMNI-EXT-021",
            context={"page": number, "reason": type(exc).__name__},
        ) from exc

    tables: list[TableGrid] = []
    for found in getattr(finder, "tables", []):
        raw = found.extract()
        cells = [[_clean_cell(cell) for cell in row] for row in raw if row]
        if not cells or not any(any(cell for cell in row) for row in cells):
            continue
        box = BBox.from_seq((found.bbox[0], found.bbox[1], found.bbox[2], found.bbox[3]))
        ruled = _rule_count(page, box) >= MIN_RULE_COUNT
        header_names: list[str] = []
        header = getattr(found, "header", None)
        if header is not None:
            names = getattr(header, "names", None) or []
            header_names = [_clean_cell(name) for name in names]
        if not header_names and cells:
            header_names = list(cells[0])
        tables.append(
            TableGrid(
                page=number,
                bbox=box,
                cells=cells,
                strategy="lines" if ruled else "text",
                ruled=ruled,
                header=header_names,
                confidence=_confidence(cells, ruled),
                pages=(number,),
            )
        )
    return mark_nested(tables)


def mark_nested(tables: list[TableGrid]) -> list[TableGrid]:
    """Attach tables that sit inside a larger table on the same page to that table."""
    if len(tables) < 2:
        return tables
    outer: list[TableGrid] = []
    inner: list[TableGrid] = []
    for table in tables:
        if any(
            other is not table
            and other.bbox.area > table.bbox.area
            and other.bbox.contains(table.bbox, tolerance=2.0)
            for other in tables
        ):
            inner.append(table)
        else:
            outer.append(table)
    for table in inner:
        parent = min(
            (
                candidate
                for candidate in outer
                if candidate.bbox.contains(table.bbox, tolerance=2.0)
            ),
            key=lambda candidate: candidate.bbox.area,
            default=None,
        )
        if parent is not None:
            parent.nested.append(table)
    return outer if outer else tables


def _header_signature(table: TableGrid) -> tuple[str, ...]:
    return tuple(normalize_text(cell) for cell in table.header)


def stitch_multipage(
    tables: list[TableGrid], *, minimum_confidence: float = 0.5
) -> list[TableGrid]:
    """Merge tables that continue on consecutive pages.

    Two tables are one table when they are on consecutive pages, carry the same
    header signature and the same column count. The merged table keeps the first
    header and every page number it came from.
    """
    if not tables:
        return []
    ordered = sorted(tables, key=lambda table: (table.page, table.bbox.y0))
    merged: list[TableGrid] = []
    for table in ordered:
        if not merged:
            merged.append(table)
            continue
        previous = merged[-1]
        same_header = _header_signature(previous) == _header_signature(table)
        same_shape = previous.columns == table.columns
        adjacent = table.page == previous.pages[-1] + 1
        if same_header and same_shape and adjacent and table.confidence >= minimum_confidence:
            body = (
                table.cells[1:] if table.cells and table.cells[0] == table.header else table.cells
            )
            previous.cells.extend(body)
            previous.pages = (*previous.pages, table.page)
            previous.confidence = min(previous.confidence, table.confidence)
            continue
        merged.append(table)
    return merged


def tables_from_words(words: list[Any], page: int) -> list[TableGrid]:
    """A coarse table from word positions, for pages that only exist as pixels.

    OCR gives words and boxes but no rules, so the grid is inferred: rows are
    word baselines, columns are the vertical bands where words start. Confidence
    is deliberately low (0.6 at best) because nothing confirmed the shape.
    """
    from omni.extract.layout import group_lines  # noqa: PLC0415 - avoids a cycle at import time

    if len(words) < 6:
        return []
    lines = group_lines(words)
    if len(lines) < 3:
        return []
    starts = sorted({round(word.bbox.x0, 1) for word in words})
    if len(starts) < 3:
        return []
    bands: list[float] = [starts[0]]
    for start in starts[1:]:
        if start - bands[-1] > 12.0:
            bands.append(start)
    if len(bands) < 2:
        return []
    grid: list[list[str]] = []
    for line in lines:
        row = ["" for _ in bands]
        for word in line.words:
            index = max(
                0, min(len(bands) - 1, sum(1 for band in bands if word.bbox.x0 >= band) - 1)
            )
            row[index] = f"{row[index]} {word.text}".strip()
        grid.append(row)
    if len(grid) < 2 or not any(any(cell for cell in row) for row in grid):
        return []
    box = lines[0].bbox
    for line in lines[1:]:
        box = box.union(line.bbox)
    filled = sum(1 for row in grid for cell in row if cell.strip())
    total = sum(len(row) for row in grid) or 1
    return [
        TableGrid(
            page=page,
            bbox=box,
            cells=grid,
            strategy="words",
            ruled=False,
            header=list(grid[0]),
            confidence=round(0.45 + 0.2 * (filled / total), 4),
            pages=(page,),
        )
    ]
