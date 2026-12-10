"""Table detection: ruled, unruled, nested, and stitched across pages.

Detection is delegated to PyMuPDF's table finder, which implements both the line
based and the text alignment based strategy. What this module adds is what the
finder does not answer: whether a table was ruled or inferred, whether one table
sits inside another, and whether two tables on consecutive pages are really one
table that continues.
"""

from __future__ import annotations

import itertools
import re
from typing import Any

import pymupdf

from omni.core.exceptions import OmniError
from omni.extract.models import BBox, TableGrid
from omni.extract.normalize import normalize_text

MIN_RULE_COUNT = 4
MIN_CELLS_FOR_CONFIDENCE = 4

#: Two rule coordinates closer than this are the same rule, not two rules.
RULE_TOLERANCE = 1.5
#: A rule only shapes the grid when it spans this share of the table's box. A
#: short underline under one cell is decoration, not a column boundary.
RULE_SPAN_SHARE = 0.6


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


def _axis_rules(page: pymupdf.Page, box: BBox) -> tuple[list[float], list[float]]:
    """The x of every vertical rule and the y of every horizontal one around the box.

    A rule is included when it crosses the box on the other axis and is long
    enough to bound a grid: it must cover ``RULE_SPAN_SHARE`` of the grid it
    belongs to. The second pass uses the grid the first pass found as its
    measure, so a rule inside a cell (an underline, the frame of a nested table)
    stays out while a boundary just outside the box still counts.
    """
    vertical: list[tuple[float, float, float]] = []  # (x, y0, y1)
    horizontal: list[tuple[float, float, float]] = []  # (y, x0, x1)

    def crosses(a0: float, a1: float, b0: float, b1: float) -> bool:
        return min(a1, b1) - max(a0, b0) > 0

    def add_vertical(x: float, y0: float, y1: float) -> None:
        low, high = min(y0, y1), max(y0, y1)
        if crosses(low, high, box.y0, box.y1):
            vertical.append((x, low, high))

    def add_horizontal(y: float, x0: float, x1: float) -> None:
        low, high = min(x0, x1), max(x0, x1)
        if crosses(low, high, box.x0, box.x1):
            horizontal.append((y, low, high))

    try:
        drawings = page.get_drawings()
    except Exception:
        return [], []
    for drawing in drawings:
        for item in drawing.get("items", []):
            kind = item[0]
            if kind == "l":
                start, end = item[1], item[2]
                if abs(start.x - end.x) <= 0.5:
                    add_vertical(start.x, start.y, end.y)
                elif abs(start.y - end.y) <= 0.5:
                    add_horizontal(start.y, start.x, end.x)
            elif kind == "re":
                rect = item[1]
                add_vertical(rect.x0, rect.y0, rect.y1)
                add_vertical(rect.x1, rect.y0, rect.y1)
                add_horizontal(rect.y0, rect.x0, rect.x1)
                add_horizontal(rect.y1, rect.x0, rect.x1)

    if not vertical or not horizontal:
        return [], []
    # First pass: how far the rules reach, so the span test measures the grid
    # itself rather than the box the finder happened to return.
    rough_height = max(high for _, _, high in vertical) - min(low for _, low, _ in vertical)
    rough_width = max(high for _, _, high in horizontal) - min(low for _, low, _ in horizontal)
    min_vertical_span = rough_height * RULE_SPAN_SHARE
    min_horizontal_span = rough_width * RULE_SPAN_SHARE
    return (
        [x for x, low, high in vertical if high - low >= min_vertical_span],
        [y for y, low, high in horizontal if high - low >= min_horizontal_span],
    )


def _cluster(values: list[float]) -> list[float]:
    """Collapse coordinates that describe the same rule into one coordinate."""
    if not values:
        return []
    ordered = sorted(values)
    groups: list[list[float]] = [[ordered[0]]]
    for value in ordered[1:]:
        if value - groups[-1][-1] <= RULE_TOLERANCE:
            groups[-1].append(value)
        else:
            groups.append([value])
    return [sum(group) / len(group) for group in groups]


def _band_index(bounds: list[float], value: float) -> int | None:
    """Which band a coordinate falls in, or None when it is outside the grid."""
    for index in range(len(bounds) - 1):
        if bounds[index] <= value <= bounds[index + 1]:
            return index
    return None


def grid_from_rules(page: pymupdf.Page, box: BBox) -> tuple[list[list[str]], BBox] | None:
    """Rebuild a ruled table's grid from the rules themselves, then fill it with words.

    The finder in front of this reads the grid off the text it can see: a column
    or a row whose text did not survive extraction is dropped, and the grid
    comes back narrower or shorter than the rules that drew it. That is how a
    table drawn with a face that has no glyphs for its cells loses a column.
    The rules are still on the page, so the grid is taken from them and the
    words are placed by geometry instead of by what the finder could read.

    Returns None when the box does not carry at least two rules on each axis.
    """
    vertical, horizontal = _axis_rules(page, box)
    xs = _cluster(vertical)
    ys = _cluster(horizontal)
    if len(xs) < 2 or len(ys) < 2:
        return None
    grid_box = BBox(xs[0], ys[0], xs[-1], ys[-1])
    cells = [["" for _ in range(len(xs) - 1)] for _ in range(len(ys) - 1)]
    try:
        words = page.get_text("words")
    except Exception:
        words = []
    for word in words:
        x0, y0, x1, y1, text = word[0], word[1], word[2], word[3], word[4]
        if not str(text).strip():
            continue
        column = _band_index(xs, (x0 + x1) / 2)
        row = _band_index(ys, (y0 + y1) / 2)
        if column is None or row is None:
            continue
        existing = cells[row][column]
        cells[row][column] = f"{existing} {text}".strip() if existing else str(text)
    if not any(any(cell for cell in row) for row in cells):
        return None
    return [[_clean_cell(cell) for cell in row] for row in cells], grid_box


def _confidence(cells: list[list[str]], ruled: bool) -> float:
    filled = sum(1 for row in cells for cell in row if cell.strip())
    total = sum(len(row) for row in cells) or 1
    fill_ratio = filled / total
    base = 0.99 if ruled else 0.86
    if filled < MIN_CELLS_FOR_CONFIDENCE:
        base -= 0.15
    return max(0.1, min(0.99, base * (0.6 + 0.4 * fill_ratio)))


def _overlap_share(box: BBox, other: BBox) -> float:
    """How much of `box` another box covers, from 0 to 1."""
    width = min(box.x1, other.x1) - max(box.x0, other.x0)
    height = min(box.y1, other.y1) - max(box.y0, other.y0)
    if width <= 0 or height <= 0:
        return 0.0
    area = max((box.x1 - box.x0) * (box.y1 - box.y0), 1e-6)
    return (width * height) / area


def _gap_between(first: BBox, second: BBox) -> float:
    """The blank space separating two boxes, zero when they touch or overlap.

    Two finder boxes a blank band apart are two tables. Two that touch are one
    table the finder split, and the rule grid covering both is the better answer.
    """
    return max(
        second.x0 - first.x1,
        first.x0 - second.x1,
        second.y0 - first.y1,
        first.y0 - second.y1,
        0.0,
    )


#: A column boundary is a blank band at least this wide that no word crosses. Word
#: spacing inside a line is 2-3 pt; a column boundary is 6 pt or more.
CORRIDOR_GAP_MIN = 6.0
#: Two corridor edges closer than this are the same boundary.
CORRIDOR_X_TOLERANCE = 1.5
#: A boundary only counts when it recurs on this many lines...
CORRIDOR_MIN_LINES = 3
#: ...and on this share of the page's lines.
CORRIDOR_MIN_SHARE = 0.6
#: In a two column table the right column holds a value, not a sentence.
VALUE_COLUMN_WORDS_MAX = 3
#: A grid with fewer rows than this is a slice of a table, not a table.
RETRY_MIN_ROWS = 3
#: Dotted leaders connect a label to a page number: that is a list or a contents
#: page, not a table, and the text strategy shreds it into cells of dots.
LEADER_DOTS_MIN = 4
LEADER_CELL_SHARE_MAX = 0.05
#: Four or more consecutive dots is a dotted leader, not text.
_LEADER = re.compile(r"\.{%d,}" % LEADER_DOTS_MIN)  # noqa: UP031 - an f-string would double the regex braces


def _page_lines(page: pymupdf.Page) -> dict[float, list]:
    """The page's words grouped by baseline, each line ordered left to right."""
    lines: dict[float, list] = {}
    for word in page.get_text("words"):
        lines.setdefault(round(word[1], 1), []).append(word)
    for words in lines.values():
        words.sort(key=lambda w: w[0])
    return lines


def _line_groups(words: list) -> list[list]:
    """Split one line where the gap is wide enough to be a column boundary."""
    groups: list[list] = [[words[0]]]
    for previous, word in itertools.pairwise(words):
        if word[0] - previous[2] >= CORRIDOR_GAP_MIN:
            groups.append([word])
        else:
            groups[-1].append(word)
    return groups


def _measure_columns(page: pymupdf.Page) -> dict[str, float]:
    """Corridor strength and value column length, both from word geometry only."""
    lines = _page_lines(page)
    if not lines:
        return {
            "lines": 0,
            "multi_column_lines": 0,
            "corridor": 0,
            "corridor_share": 0.0,
            "columns": 0,
            "value_words": 0.0,
        }
    left: dict[float, set] = {}
    right: dict[float, set] = {}
    for baseline, words in lines.items():
        for previous, word in itertools.pairwise(words):
            if word[0] - previous[2] >= CORRIDOR_GAP_MIN:
                # A boundary is a column's left edge or the previous column's right
                # edge: a numeric column is right aligned as often as left aligned.
                left.setdefault(round(word[0] / CORRIDOR_X_TOLERANCE), set()).add(baseline)
                right.setdefault(round(previous[2] / CORRIDOR_X_TOLERANCE), set()).add(baseline)
    edges = [len(seen) for seen in left.values()] + [len(seen) for seen in right.values()]
    corridor = max(edges, default=0)
    widths: list[int] = []
    value: list[int] = []
    for words in lines.values():
        groups = _line_groups(words)
        widths.append(len(groups))
        if len(groups) >= 2:
            value.append(len(groups[-1]))
    value.sort()
    middle = len(value) // 2
    median = (
        0.0
        if not value
        else (float(value[middle]) if len(value) % 2 else (value[middle - 1] + value[middle]) / 2)
    )
    return {
        "lines": len(lines),
        "multi_column_lines": sum(1 for width in widths if width >= 2),
        "corridor": corridor,
        "corridor_share": corridor / len(lines),
        "columns": max(widths, default=0),
        "value_words": median,
    }


def looks_like_unruled_table(measured: dict[str, float]) -> bool:
    """Whether the page's words are laid out in columns the line finder cannot see.

    The finder is asked for drawn lines. A table with no vertical rules is invisible
    to it, so a page that reads as a grid to a person comes back empty. This says
    whether a second attempt with the text strategy is worth making.

    The gate is biased towards refusing. A table it refuses shows up as "no table on
    this page", which a reader can see and work around. A table it invents shows up as
    wrong rows inside a report, which a reader cannot see. So a numbered list, whose
    value column is a sentence, is refused even though its geometry is a two column
    grid.
    """
    if measured["corridor"] < CORRIDOR_MIN_LINES:
        return False
    if measured["corridor_share"] < CORRIDOR_MIN_SHARE:
        return False
    if measured["columns"] >= 3:
        return True
    return measured["columns"] == 2 and measured["value_words"] <= VALUE_COLUMN_WORDS_MAX


def _retry_is_complete(table: Any, measured: dict[str, float]) -> bool:
    """Whether the text strategy returned the page's grid rather than a slice of it.

    A grid with two rows reads as a successful detection and is worse than none: the
    caller cannot tell it is looking at a fragment. The row count is the firm test.
    The column count is not held to equality: the finder merges two adjacent columns
    into one on a real table (measured on the Shewhart constants page, ten columns by
    corridor and nine in the grid), so a grid is refused only when it lost more than
    half the columns the corridors describe.
    """
    rows = [row for row in table.extract() if row]
    if len(rows) < RETRY_MIN_ROWS:
        return False
    cells = [cell.strip() for row in rows for cell in row if cell and cell.strip()]
    leaders = sum(1 for cell in cells if _LEADER.search(cell))
    if cells and leaders / len(cells) > LEADER_CELL_SHARE_MAX:
        return False
    columns = max((len(row) for row in rows), default=0)
    if columns < max(2, (measured["columns"] + 1) // 2):
        return False
    return len(rows) >= (measured["multi_column_lines"] + 1) // 2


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

    found_tables = list(getattr(finder, "tables", []))
    if not found_tables:
        measured = _measure_columns(page)
        if looks_like_unruled_table(measured):
            # The rules drew nothing the finder could use, but the words are in
            # columns. Ask again on text alignment: this is the only path that finds
            # a table with no vertical rules at all.
            try:
                retry = page.find_tables(strategy="text")
            except Exception as exc:
                raise TableDetectionError(
                    "table detection failed on this page",
                    code="OMNI-EXT-021",
                    context={"page": number, "reason": type(exc).__name__},
                ) from exc
            found_tables = [
                table
                for table in getattr(retry, "tables", [])
                if _retry_is_complete(table, measured)
            ]
    # Every box the finder reported, so a rule grid that swallows a neighbour can
    # be recognised: `grid_from_rules` reads all the rules crossing the box on its
    # own axis, and on a page with two ruled tables the lower table's horizontals
    # pass its span test. Measured: two ruled tables on one page came back as two
    # objects carrying the same 7x4 grid, both holding all fourteen rows.
    boxes = [
        BBox.from_seq((item.bbox[0], item.bbox[1], item.bbox[2], item.bbox[3]))
        for item in found_tables
    ]
    tables: list[TableGrid] = []
    for index, found in enumerate(found_tables):
        raw = found.extract()
        cells = [[_clean_cell(cell) for cell in row] for row in raw if row]
        if not cells or not any(any(cell for cell in row) for row in cells):
            continue
        box = BBox.from_seq((found.bbox[0], found.bbox[1], found.bbox[2], found.bbox[3]))
        ruled = _rule_count(page, box) >= MIN_RULE_COUNT
        if ruled:
            # The rules drew the grid; the finder only reports what its text
            # showed it. Keep the finder's grid unless the rules describe one
            # with more rows or columns than it returned.
            from_rules = grid_from_rules(page, box)
            if from_rules is not None:
                rule_cells, rule_box = from_rules
                row_height = (box.y1 - box.y0) / max(len(cells), 1)
                swallows_neighbour = any(
                    _overlap_share(rule_box, other) > 0.0 and _gap_between(box, other) > row_height
                    for position, other in enumerate(boxes)
                    if position != index
                )
                if not swallows_neighbour and (
                    len(rule_cells) > len(cells)
                    or len(rule_cells[0]) > max((len(row) for row in cells), default=0)
                ):
                    cells = rule_cells
                    box = box.union(rule_box)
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
