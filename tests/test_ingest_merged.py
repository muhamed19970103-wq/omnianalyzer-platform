"""Merged cells: the reader keeps the ranges and the table gets the value in every cell."""

from __future__ import annotations

from pathlib import Path

import openpyxl

from omni.ingest.headers import expand_merged
from omni.ingest.readers import read_workbook


def merged_workbook(path: Path) -> Path:
    """A workbook with a merged title row and a merged total label."""
    book = openpyxl.Workbook()
    sheet = book.active
    sheet["A1"] = "report"
    sheet.merge_cells("A1:C1")
    sheet["A2"], sheet["B2"], sheet["C2"] = "item", "qty", "amount"
    sheet["A3"], sheet["B3"], sheet["C3"] = "bean", 10, 250
    sheet["A5"] = "total"
    sheet.merge_cells("A5:B5")
    sheet["C5"] = 346
    book.save(path)
    return path


def test_the_reader_hands_back_the_merged_ranges(tmp_path: Path) -> None:
    """The merged ranges survive the reader instead of being flattened away."""
    sheet = read_workbook(merged_workbook(tmp_path / "merged.xlsx"))[0]
    assert sheet.merged_ranges, "a merged workbook must report its ranges"


def test_merged_cells_are_expanded_before_the_table_is_read(tmp_path: Path) -> None:
    """Every cell of a merged range carries the top-left value."""
    sheet = read_workbook(merged_workbook(tmp_path / "merged.xlsx"))[0]
    rows, expanded = expand_merged([list(row) for row in sheet.rows], sheet.merged_ranges)
    assert expanded == 3
    assert rows[0] == ["report", "report", "report"]
    assert rows[4][0] == "total"
    assert rows[4][1] == "total"
    assert rows[4][2] == 346
