"""Excel export that keeps its arithmetic live.

A derived figure is written as a formula over the cells its inputs landed in,
not as a pasted number, so a reader who changes an input sees the total move.
Excel stores numbers as binary floats, so each figure also carries its exact
decimal text in a column beside its table: the workbook computes, the string
proves.

The two extra columns belong to the table they sit beside. They used to sit at
fixed columns D and E for every table, so any table of four columns or more was
written over them and lost both the exact text and the source link.
"""

from __future__ import annotations

from pathlib import Path

from openpyxl import Workbook
from openpyxl.drawing.image import Image as WorkbookImage
from openpyxl.styles import Font
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

from omni.branding.money import is_money
from omni.format.numbers import money_places
from omni.reporting.model import Figure, FormulaCell, NumberCell, Report, ReportError, Table
from omni.reporting.numbers import report_number

__all__ = ["to_xlsx"]

#: One empty column between a table's last column and its exact-value column.
EXACT_GAP = 2

EXACT_HEADER = {"ar": "القيمة النصية الدقيقة", "en": "Exact value"}
SOURCE_HEADER = {"ar": "المصدر", "en": "Source"}

#: A money figure reads with a thousands separator and two decimals, the way the
#: Word and HTML exports print it. An integer count carries no decimals.
#: السالب بين قوسين في الإكسل كمان، زي الورق: الصيغة بتغطي الموجب والسالب.
MONEY_FORMAT = "#,##0.00;(#,##0.00)"
COUNT_FORMAT = "#,##0"

#: Excel's own limits: a sheet name is 31 characters and cannot hold these.
SHEET_NAME_LIMIT = 31
_FORBIDDEN_IN_NAME = "[]:*?/\\"

#: The block a report's tables start at, and how far a reader can scroll before
#: the header row leaves the window: the header is frozen and filtered so the
#: client who opens the workbook can sort and filter the figures themselves.
FREEZE_FROM = 3
HEADER_ROW = 2


def _sheet_name(workbook: Workbook, caption: str, lang: str) -> str:
    """A sheet name from a table's caption: legal, unique, and readable."""
    cleaned = "".join(
        " " if character in _FORBIDDEN_IN_NAME else character for character in caption
    )
    name = (cleaned.strip() or ("جدول" if lang == "ar" else "Table"))[:SHEET_NAME_LIMIT]
    taken = {sheet.title for sheet in workbook.worksheets}
    if name not in taken:
        return name
    for index in range(2, 100):
        suffix = f" {index}"
        candidate = name[: SHEET_NAME_LIMIT - len(suffix)] + suffix
        if candidate not in taken:
            return candidate
    raise ReportError(f"too many tables named {caption!r}")


def _number_format(cell: NumberCell) -> str:
    """How Excel should show this figure: the same digits the printed page shows.

    الورق هو المرجع. الرقم اللي بيتطبع بخانتين عشريتين لازم يظهر في إكسل بخانتين
    برضه: `General` كان بيسيب الرقم على شكل float، فإكسل يشيل فواصل الآلاف ويقص
    الخانات — 333,374.17 على الورق و333374.2 في الملف، و22.50 مقابل 22.5. رقمين
    لنفس القيمة في نسختين من نفس التقرير مش رقمين، ده غلط.
    """
    if is_money(cell.unit, cell.note_ar):
        # خانات العملة نفسها: الين صفر، الدينار الكويتي تلاتة، الجنيه خانتين.
        # ``MONEY_FORMAT`` المحبوس على خانتين كان بيضيّع الخانة التالتة في
        # تقرير الإكسل ويوري الين «1,234.00».
        places = money_places(cell.unit)
        body = "#,##0" + ("." + "0" * places if places else "")
        return f"{body};({body})"
    printed = report_number(cell.value, cell.unit, cell.note_ar).strip("()")
    decimals = len(printed.partition(".")[2])
    return f"#,##0.{'0' * decimals}" if decimals else COUNT_FORMAT


def _fit_columns(worksheet: Worksheet, widths: dict[int, int]) -> None:
    """Column widths from the widest text the reader will see.

    إكسل بيطبع `###` بدل الرقم لو العمود أضيق من نصه. رقم صح مش مقروء مش
    «شكل وحش»: القارئ مش شايف الرقم خالص، وده أسوأ من رقم غلط باين.
    """
    for column, length in widths.items():
        worksheet.column_dimensions[get_column_letter(column)].width = min(max(length + 2, 10), 60)


def _write_table(worksheet: Worksheet, table: Table, row: int, lang: str) -> int:
    """Write one table and return the next free row."""
    caption = table.caption_ar if lang == "ar" else table.caption_en
    worksheet.cell(row=row, column=1, value=caption).font = Font(bold=True)
    row += 1
    headers = table.headers_ar if lang == "ar" else table.headers_en
    widths: dict[int, int] = {}
    for column, name in enumerate(headers, start=1):
        worksheet.cell(row=row, column=column, value=name).font = Font(bold=True)
        widths[column] = len(name)
    # The exact-value and source columns come after this table's own width, so a
    # five-column table no longer overwrites them and they no longer overwrite it.
    exact_column = len(headers) + EXACT_GAP
    source_column = exact_column + 1
    worksheet.cell(row=row, column=exact_column, value=EXACT_HEADER[lang]).font = Font(bold=True)
    worksheet.cell(row=row, column=source_column, value=SOURCE_HEADER[lang]).font = Font(bold=True)
    header_row = row
    row += 1
    addresses: dict[str, str] = {}
    written: dict[str, object] = {}
    for cells in table.rows:
        for column, cell in enumerate(cells, start=1):
            if isinstance(cell, NumberCell):
                target = worksheet.cell(row=row, column=column)
                target.value = float(cell.value)
                target.number_format = _number_format(cell)
                addresses[cell.label_ar] = target.coordinate
                written[cell.label_ar] = cell.value
                printed = report_number(cell.value, cell.unit, cell.note_ar)
                widths[column] = max(widths.get(column, 0), len(printed))
                widths[exact_column] = max(widths.get(exact_column, 0), len(str(cell.value)))
                worksheet.cell(row=row, column=exact_column, value=str(cell.value))
                source = worksheet.cell(row=row, column=source_column, value=cell.ref.source_id)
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
                printed = report_number(cell.value_from(written), cell.unit, cell.note_ar)  # type: ignore[arg-type]
                widths[column] = max(widths.get(column, 0), len(printed))
                worksheet.cell(row=row, column=exact_column, value=cell.expression)
                source = worksheet.cell(row=row, column=source_column, value=cell.ref.source_id)
                source.hyperlink = cell.ref.href()
                widths[source_column] = max(widths.get(source_column, 0), len(cell.ref.source_id))
            else:
                # نص من الملف بيتكتب نص **صراحة**: openpyxl بيعلّم أي قيمة بتبدأ
                # بـ`=` كصيغة حيّة (`data_type='f'`)، فعمود اسمه «=cmd|…» كان
                # بيتفتح في إكسل كصيغة. الخلية دي نص، مش معادلة.
                text_cell = worksheet.cell(row=row, column=column, value=str(cell))
                text_cell.data_type = "s"
                widths[column] = max(widths.get(column, 0), len(str(cell)))
        row += 1
    # The reader who wants to work on the numbers gets the header row frozen and
    # a filter over the table: without them every scroll loses the column names.
    worksheet.freeze_panes = f"A{header_row + 1}"
    worksheet.auto_filter.ref = f"A{header_row}:{get_column_letter(source_column)}{row - 1}"
    _fit_columns(worksheet, widths)
    return row + 1


def to_xlsx(report: Report, path: str | Path, *, lang: str = "ar") -> Path:
    """Write the report to a workbook, with formulas left as formulas."""
    from omni.commercial.guards import require_export  # noqa: PLC0415 - the gate loads when a file is written

    require_export()
    if lang not in ("ar", "en"):
        raise ReportError(f"lang must be 'ar' or 'en', not {lang!r}")
    workbook = Workbook()
    cover = workbook.active
    cover.title = (report.title_ar if lang == "ar" else report.title_en)[:31]
    # An Arabic report opens on the right, like the Word and HTML exports: without
    # this the sheet reads left to right and the first column lands on the left.
    cover.sheet_view.rightToLeft = lang == "ar"
    cover.cell(row=1, column=1, value=report.title_ar if lang == "ar" else report.title_en)
    cover.cell(row=1, column=1).font = Font(bold=True, size=14)
    if report.approval_flag:
        # العلامة على الغلاف: اللي بيفتح الشيت لازم يشوفها قبل ما يلمس رقم.
        cover.cell(row=2, column=1, value=report.approval_flag).font = Font(bold=True, size=10)
    tables = [
        block for section in report.sections for block in section.blocks if isinstance(block, Table)
    ]
    # One table reads best under its own heading; several tables need a sheet
    # each, because a filter and a frozen header only make sense over one range.
    several = len(tables) > 1
    row = 3
    for section in report.sections:
        heading = section.heading_ar if lang == "ar" else section.heading_en
        cover.cell(row=row, column=1, value=heading).font = Font(bold=True, size=12)
        row += 1
        for block in section.blocks:
            if isinstance(block, Table):
                if not several:
                    row = _write_table(cover, block, row, lang)
                    continue
                caption = block.caption_ar if lang == "ar" else block.caption_en
                name = _sheet_name(workbook, caption, lang)
                sheet = workbook.create_sheet(name)
                sheet.sheet_view.rightToLeft = lang == "ar"
                # The sheet is named after the table, and its first row is the
                # caption, so the header row is row two and the data starts at row
                # three: the frozen row is the one a reader has to keep in sight.
                _write_table(sheet, block, 1, lang)
                cover.cell(
                    row=row,
                    column=1,
                    value=f"{caption} → {name}",
                )
                row += 1
            elif isinstance(block, Figure):
                drawn = Path(block.image_path) if block.image_path else None
                if drawn is not None and drawn.exists():
                    cover.add_image(WorkbookImage(str(drawn)), f"A{row}")
                    cover.cell(
                        row=row + 22,
                        column=1,
                        value=f"[chart {block.chart_id}] {block.spec_path}",
                    )
                    row += 24
                else:
                    cover.cell(
                        row=row,
                        column=1,
                        value=f"[chart {block.chart_id}] {block.spec_path}",
                    )
                    row += 2
            else:
                cover.cell(
                    row=row, column=1, value=block.text_ar if lang == "ar" else block.text_en
                )
                row += 1
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    workbook.save(target)
    return target
