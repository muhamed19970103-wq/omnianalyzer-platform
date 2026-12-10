"""Header detection, multi-table detection and merged-cell expansion.

Sheets are not tables. A real workbook has a title row, a blank row, a header
row, data, then a second table below it, sometimes side by side. The detector
scores candidate header rows on evidence that does not depend on the language:
how many cells are non-empty, how many are text while the rows below are not,
and whether the names are unique.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Final

from omni.ingest.locale import EN_US, parse_number, parse_temporal

CELL_REF: Final[re.Pattern[str]] = re.compile(r"^([A-Z]+)(\d+):([A-Z]+)(\d+)$")
MAX_HEADER_SCAN: Final[int] = 20
# A header is looked for at the top of a block, never half-way down a 50,000-row
# sheet. Scoring every row of a long block made a large workbook look frozen:
# the scan cost grew with the rows while the answer never moved past the top.
MAX_BLOCK_SCAN: Final[int] = 200
HEADER_TEXT_RATIO: Final[float] = 0.6
HEADER_MIN_FILL: Final[float] = 0.5


def column_index(letters: str) -> int:
    """Convert a spreadsheet column label (``AB``) to a zero-based index."""
    value = 0
    for char in letters:
        value = value * 26 + (ord(char) - ord("A") + 1)
    return value - 1


def normalize_range(range_ref: object) -> str | None:
    """Convert a calamine merged range (string or tuple of two cells) to ``A1:B2``."""
    if isinstance(range_ref, str):
        return range_ref
    if isinstance(range_ref, (tuple, list)) and len(range_ref) == 2:
        first, second = range_ref
        if (
            isinstance(first, (tuple, list))
            and isinstance(second, (tuple, list))
            and len(first) == 2
            and len(second) == 2
        ):
            return (
                f"{_column_label(int(first[1]))}{int(first[0]) + 1}:"
                f"{_column_label(int(second[1]))}{int(second[0]) + 1}"
            )
    return None


def _column_label(index: int) -> str:
    label = ""
    current = index + 1
    while current:
        current, remainder = divmod(current - 1, 26)
        label = chr(ord("A") + remainder) + label
    return label


def parse_range(range_ref: str) -> tuple[int, int, int, int] | None:
    """Parse ``A1:B2`` into ``(row_start, row_end, col_start, col_end)`` zero-based."""
    match = CELL_REF.match(range_ref.replace("$", "").strip().upper())
    if match is None:
        return None
    first_col, first_row, last_col, last_row = match.groups()
    return (
        int(first_row) - 1,
        int(last_row) - 1,
        column_index(first_col),
        column_index(last_col),
    )


def expand_merged(rows: list[list[Any]], ranges: Sequence[str]) -> tuple[list[list[Any]], int]:
    """Copy each merged range's top-left value into every cell of the range."""
    if not ranges:
        return rows, 0
    expanded = 0
    width = max((len(row) for row in rows), default=0)
    for row in rows:
        row.extend([None] * (width - len(row)))
    for raw_range in ranges:
        normalized = normalize_range(raw_range)
        if normalized is None:
            continue
        parsed = parse_range(normalized)
        if parsed is None:
            continue
        row_start, row_end, col_start, col_end = parsed
        if row_start >= len(rows):
            continue
        row_end = min(row_end, len(rows) - 1)
        source_row = rows[row_start]
        if col_start >= len(source_row):
            continue
        value = source_row[col_start]
        if value is None:
            continue
        for row_index in range(row_start, row_end + 1):
            target = rows[row_index]
            if len(target) < col_end + 1:
                target.extend([None] * (col_end + 1 - len(target)))
            for col_index in range(col_start, col_end + 1):
                if row_index == row_start and col_index == col_start:
                    continue
                # The readers hand empty cells back as "" and not None, so a
                # merged range never expanded until both forms counted as empty.
                cell = target[col_index]
                if cell is None or (isinstance(cell, str) and not cell.strip()):
                    target[col_index] = value
                    expanded += 1
    return rows, expanded


def _is_blank(row: Sequence[Any]) -> bool:
    return all(value is None or str(value).strip() == "" for value in row)


def _fill_ratio(row: Sequence[Any]) -> float:
    if not row:
        return 0.0
    return sum(1 for value in row if value is not None and str(value).strip() != "") / len(row)


def _text_ratio(row: Sequence[Any]) -> float:
    filled = [value for value in row if value is not None and str(value).strip() != ""]
    if not filled:
        return 0.0
    texty = sum(
        1
        for value in filled
        if parse_number(str(value), EN_US) is None and parse_temporal(str(value), EN_US) is None
    )
    return texty / len(filled)


def header_score(rows: Sequence[Sequence[Any]], index: int) -> float:
    """Score how much a row looks like a header of the rows below it."""
    row = rows[index]
    if _is_blank(row):
        return 0.0
    fill = _fill_ratio(row)
    texty = _text_ratio(row)
    unique = len({str(value) for value in row if value is not None}) / max(1, len(row))
    below = [
        rows[other]
        for other in range(index + 1, min(index + 4, len(rows)))
        if not _is_blank(rows[other])
    ]
    if not below:
        return 0.0
    below_texty = sum(_text_ratio(candidate) for candidate in below) / len(below)
    # A header is text-heavy while the data under it is not, and it is filled.
    contrast = max(0.0, texty - below_texty)
    return 0.35 * fill + 0.35 * texty + 0.15 * unique + 0.15 * contrast


@dataclass(frozen=True, slots=True)
class TableSpan:
    """A rectangular block of cells inside a sheet."""

    header_row: int
    first_data_row: int
    last_data_row: int
    first_column: int
    last_column: int

    @property
    def rows(self) -> int:
        """Number of data rows."""
        return self.last_data_row - self.first_data_row + 1

    def to_dict(self) -> dict[str, int]:
        """Serialise for the report."""
        return {
            "header_row": self.header_row,
            "first_data_row": self.first_data_row,
            "last_data_row": self.last_data_row,
            "first_column": self.first_column,
            "last_column": self.last_column,
        }


def detect_header(
    rows: Sequence[Sequence[Any]], *, start: int = 0, scan: int = MAX_HEADER_SCAN
) -> int | None:
    """Return the most likely header row index, or ``None`` when none scores well."""
    best_index: int | None = None
    best_score = 0.0
    for index in range(start, min(start + scan, len(rows))):
        score = header_score(rows, index)
        if score > best_score:
            best_score = score
            best_index = index
    if best_index is None or best_score < 0.45:
        return None
    return best_index


def detect_tables(rows: Sequence[Sequence[Any]]) -> list[TableSpan]:
    """Split a sheet into tables separated by fully blank rows."""
    spans: list[TableSpan] = []
    index = 0
    while index < len(rows):
        if _is_blank(rows[index]):
            index += 1
            continue
        block_start = index
        while index < len(rows) and not _is_blank(rows[index]):
            index += 1
        block_end = index - 1
        header = detect_header(
            rows, start=block_start, scan=min(block_end - block_start + 1, MAX_BLOCK_SCAN)
        )
        if header is None:
            continue
        block = rows[header : block_end + 1]
        width = max((len(row) for row in block), default=0)
        if width == 0 or block_end == header:
            continue
        # Trim trailing empty columns.
        last_column = width - 1
        while last_column >= 0 and all(
            len(row) <= last_column
            or row[last_column] is None
            or str(row[last_column]).strip() == ""
            for row in block
        ):
            last_column -= 1
        if last_column < 0:
            continue
        spans.append(
            TableSpan(
                header_row=header,
                first_data_row=header + 1,
                last_data_row=block_end,
                first_column=0,
                last_column=last_column,
            )
        )
    return spans
