"""Excel export that keeps its arithmetic live.

A derived figure is written as a formula over the cells its inputs landed in,
not as a pasted number, so a reader who changes an input sees the total move.
Excel stores numbers as binary floats, so each figure also carries its exact
decimal text in the neighbouring column: the workbook computes, the string
proves.
"""

from __future__ import annotations

from pathlib import Path

from openpyxl import Workbook
from openpyxl.drawing.image import Image as WorkbookImage
from openpyxl.styles import Font
from openpyxl.worksheet.worksheet import Worksheet

from omni.reporting.model import Figure, FormulaCell, NumberCell, Report, ReportError, Table

__all__ = ["to_xlsx"]

VALUE_COLUMN = 2
EXACT_COLUMN = 4
SOURCE_COLUMN = 5


def _write_table(worksheet: Worksheet, table: Table, row: int, lang: str) -> int:
    """Write one table and return the next free row."""
    caption = table.caption_ar if lang == "ar" else table.caption_en
    worksheet.cell(row=row, column=1, value=caption).font = Font(bold=True)
    row += 1
    headers = table.headers_ar if lang == "ar" else table.headers_en
    for column, name in enumerate(headers, start=1):
        worksheet.cell(row=row, column=column, value=name).font = Font(bold=True)
    row += 1
    addresses: dict[str, str] = {}
    for cells in table.rows:
        for column, cell in enumerate(cells, start=1):
            if isinstance(cell, NumberCell):
                target = worksheet.cell(row=row, column=column)
                target.value = float(cell.value)
                addresses[cell.label_ar] = target.coordinate
                worksheet.cell(row=row, column=EXACT_COLUMN, value=str(cell.value))
                source = worksheet.cell(row=row, column=SOURCE_COLUMN, value=cell.ref.source_id)
                source.hyperlink = cell.ref.href()
            elif isinstance(cell, FormulaCell):
                expression = cell.expression
                for name in cell.dependencies:
                    if name not in addresses:
                        raise ReportError(
                            f"{cell.label_ar}: dependency {name!r} is not in the rows above it"
                        )
                    expression = expression.replace("{" + name + "}", addresses[name])
                target = worksheet.cell(row=row, column=column, value="=" + expression)
                target.font = Font(italic=True)
                worksheet.cell(row=row, column=EXACT_COLUMN, value=cell.expression)
                source = worksheet.cell(row=row, column=SOURCE_COLUMN, value=cell.ref.source_id)
                source.hyperlink = cell.ref.href()
            else:
                worksheet.cell(row=row, column=column, value=str(cell))
        row += 1
    return row + 1


def to_xlsx(report: Report, path: str | Path, *, lang: str = "ar") -> Path:
    """Write the report to a workbook, with formulas left as formulas."""
    from omni.commercial.guards import require_export  # noqa: PLC0415 - the gate loads when a file is written

    require_export()
    if lang not in ("ar", "en"):
        raise ReportError(f"lang must be 'ar' or 'en', not {lang!r}")
    workbook = Workbook()
    worksheet = workbook.active
    worksheet.title = (report.title_ar if lang == "ar" else report.title_en)[:31]
    worksheet.cell(row=1, column=1, value=report.title_ar if lang == "ar" else report.title_en)
    worksheet.cell(row=1, column=1).font = Font(bold=True, size=14)
    worksheet.cell(
        row=2, column=EXACT_COLUMN, value="القيمة النصية الدقيقة" if lang == "ar" else "Exact value"
    )
    worksheet.cell(row=2, column=SOURCE_COLUMN, value="المصدر" if lang == "ar" else "Source")
    row = 4
    for section in report.sections:
        heading = section.heading_ar if lang == "ar" else section.heading_en
        worksheet.cell(row=row, column=1, value=heading).font = Font(bold=True, size=12)
        row += 1
        for block in section.blocks:
            if isinstance(block, Table):
                row = _write_table(worksheet, block, row, lang)
            elif isinstance(block, Figure):
                drawn = Path(block.image_path) if block.image_path else None
                if drawn is not None and drawn.exists():
                    worksheet.add_image(WorkbookImage(str(drawn)), f"A{row}")
                    worksheet.cell(
                        row=row + 22,
                        column=1,
                        value=f"[chart {block.chart_id}] {block.spec_path}",
                    )
                    row += 24
                else:
                    worksheet.cell(
                        row=row,
                        column=1,
                        value=f"[chart {block.chart_id}] {block.spec_path}",
                    )
                    row += 2
            else:
                worksheet.cell(
                    row=row, column=1, value=block.text_ar if lang == "ar" else block.text_en
                )
                row += 1
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    workbook.save(target)
    return target
