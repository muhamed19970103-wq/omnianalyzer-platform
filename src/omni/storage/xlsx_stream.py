"""Workbook export for a table too big to hold.

The report writer in :mod:`omni.reporting.xlsx` builds a workbook in memory and
styles every cell; that is right for a report with a few hundred rows and wrong
for a data export, where a ten-million-row table is 500 MB of workbook before a
single style is applied. This module writes the workbook straight to disk, one
row at a time, in constant memory.

Two things it does that the in-memory writer cannot:

* **it splits at Excel's limit.** A worksheet holds 1,048,576 rows, so a bigger
  export becomes several sheets (``data 1``, ``data 2``, ...) and the workbook
  says so on its first sheet. A writer that ignores this produces a file Excel
  refuses to open, which is worse than a slow one;
* **it checks cancellation between batches**, so closing the window stops the
  export instead of waiting for it.
"""

from __future__ import annotations

import math
import os
import re
import time
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any, Final, cast

from omni.core.exceptions import OmniError

_INF = math.inf

#: A plain column name and nothing else: no quote, no space, no comment.
_PLAIN_NAME = re.compile(r"^[^\W\d]\w*$", re.UNICODE)


def identifier(name: str) -> str:
    """Accept a plain column name and refuse anything else."""
    if not _PLAIN_NAME.match(name):
        raise ValueError(f"{name!r} is not a plain column name")
    return name


__all__ = ["EXCEL_MAX_ROWS", "ExportResult", "export_query", "export_rows"]

#: Excel refuses a worksheet with more rows than this, header included.
EXCEL_MAX_ROWS: Final[int] = 1_048_576

#: Rows read from the database per round trip. Big enough to keep the loop
#: cheap, small enough that the export holds a few MB and not the table.
BATCH_ROWS: Final[int] = 50_000

#: Environment key that picks the workbook writer: ``xlsxwriter`` (default) or ``direct``.
WRITER_ENV: Final[str] = "OMNI_XLSX_WRITER"


class ExportError(OmniError):
    """Raised when a workbook export cannot be written."""

    def __init__(
        self, message: str, *, code: str = "OMNI-REPORT-090", context: dict[str, Any] | None = None
    ) -> None:
        """Build the error with a taxonomy code and a context mapping."""
        super().__init__(message, code=code, context=context or {})


@dataclass(frozen=True, slots=True)
class ExportResult:
    """What the export wrote."""

    path: Path
    rows: int
    sheets: int
    bytes: int
    seconds: float
    truncated_at: int

    def to_dict(self) -> dict[str, Any]:
        """Serialise for the oplog and the report."""
        return {
            "path": str(self.path),
            "rows": self.rows,
            "sheets": self.sheets,
            "bytes": self.bytes,
            "seconds": round(self.seconds, 3),
            "truncated_at": self.truncated_at,
        }


def export_query(
    connection: Any,
    sql: str,
    target: str | Path,
    *,
    title: str = "",
    params: Any = None,
    batch_rows: int = BATCH_ROWS,
    cancellation: Any = None,
    max_rows: int | None = None,
    numeric_formats: dict[str, str] | None = None,
    writer: str | None = None,
    right_to_left: bool = True,
) -> ExportResult:
    """Write the rows of ``sql`` to a workbook, streaming, splitting sheets.

    ``max_rows`` is a declared cap: when it is reached the export stops and says
    so in the result, instead of writing a file that pretends to be complete.
    """
    from omni.commercial.guards import require_export

    require_export()
    choice = (writer or os.environ.get(WRITER_ENV, "xlsxwriter")).lower()
    if choice == "direct":
        from omni.storage.xlsx_direct import export_query_direct

        return cast(
            ExportResult,
            export_query_direct(
                connection,
                sql,
                target,
                title=title,
                params=params,
                batch_rows=batch_rows,
                cancellation=cancellation,
                max_rows=max_rows,
                max_sheet_rows=EXCEL_MAX_ROWS,
                result_factory=ExportResult,
                error_factory=ExportError,
            ),
        )
    if choice != "xlsxwriter":
        raise ExportError(f"unknown workbook writer {choice!r}; use 'xlsxwriter' or 'direct'")

    return _write_workbook(
        connection,
        sql,
        target,
        title=title,
        params=params,
        batch_rows=batch_rows,
        cancellation=cancellation,
        max_rows=max_rows,
        numeric_formats=numeric_formats,
        right_to_left=right_to_left,
    )


def _write_workbook(
    connection: Any,
    sql: str,
    target: str | Path,
    *,
    title: str,
    params: Any,
    batch_rows: int,
    cancellation: Any,
    max_rows: int | None,
    numeric_formats: dict[str, str] | None,
    right_to_left: bool,
) -> ExportResult:
    """The xlsxwriter path: stream the rows with one number format per column."""
    import xlsxwriter

    target = Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    started = time.perf_counter()
    workbook = xlsxwriter.Workbook(
        str(target),
        {"constant_memory": True, "in_memory": False, "strings_to_numbers": False},
    )
    formats = {
        "header": workbook.add_format({"bold": True}),
        "title": workbook.add_format({"bold": True, "font_size": 14}),
        "date": workbook.add_format({"num_format": "yyyy-mm-dd"}),
        "datetime": workbook.add_format({"num_format": "yyyy-mm-dd hh:mm:ss"}),
    }
    # صيغة رقم واحدة لكل عمود، وخاناتها بتتحسب من قيمه: عمود فيه 0.0035
    # ماينفعش ياخد "#,##0.00" (بتعرضه 0.00)، وعمود فيه 1,234,567 ماينفعش
    # ياخد General (بلا فواصل).
    number_formats: dict[int, Any] = {}

    def number_format(places: int) -> Any:
        """The workbook format for a column that needs ``places`` decimals."""
        if places not in number_formats:
            pattern = "#,##0" if places == 0 else "#,##0." + "0" * places
            number_formats[places] = workbook.add_format({"num_format": pattern})
        return number_formats[places]

    for name, pattern in (numeric_formats or {}).items():
        formats[name] = workbook.add_format({"num_format": pattern})

    rows_written = 0
    sheets = 0
    truncated_at = 0
    worksheet: Any = None
    next_row = 0
    try:
        cursor = connection.execute(sql, params) if params is not None else connection.execute(sql)
        columns = [str(description[0]) for description in cursor.description or []]
        if not columns:
            raise ExportError("the query returned no columns to export")
        places = _whole_column_places(connection, sql, params, batch_rows, columns)
        # نفس الاستعلام تاني للكتابة: الخانات اتحسبت من كل الصفوف فوق.
        cursor = connection.execute(sql, params) if params is not None else connection.execute(sql)
        while True:
            batch = cursor.fetchmany(batch_rows)
            if not batch:
                break
            for row in batch:
                if worksheet is None or next_row >= EXCEL_MAX_ROWS:
                    worksheet = _new_sheet(
                        workbook, sheets, columns, title, formats, right_to_left=right_to_left
                    )
                    sheets += 1
                    next_row = 2 if (sheets == 1 and title) else 1
                _write_cells(
                    worksheet, next_row, row, formats, places=places, number_format=number_format
                )
                next_row += 1
                rows_written += 1
                if max_rows is not None and rows_written >= max_rows:
                    truncated_at = rows_written
                    break
            if cancellation is not None:
                cancellation.checkpoint()
            if truncated_at:
                break
    finally:
        workbook.close()
    return ExportResult(
        path=target,
        rows=rows_written,
        sheets=max(1, sheets),
        bytes=target.stat().st_size,
        seconds=time.perf_counter() - started,
        truncated_at=truncated_at,
    )


def _whole_column_places(
    connection: Any, sql: str, params: Any, batch_rows: int, columns: list[str]
) -> list[int]:
    """خانات كل عمود من كل صفوفه، مش من أول دفعة.

    العمود اللي أول ٥٠٬٠٠٠ صف فيه أعداد صحيحة وآخره 0.5 كان بياخد صفر خانات،
    والخلية الأخيرة بتتعرض 1. القرار للعمود كله، فبنقرا النتيجة مرة لحساب
    الخانات وبعدها نعيد الاستعلام للكتابة. الذاكرة ثابتة، والاستعلام بيتنفّذ
    مرتين على نفس الاتصال.
    """
    from omni.branding.money import is_money
    from omni.format.numbers import places_from_widest, shown_places

    money = [is_money("", name) for name in columns]
    widest = [0] * len(columns)
    cursor = connection.execute(sql, params) if params is not None else connection.execute(sql)
    while True:
        batch = cursor.fetchmany(batch_rows)
        if not batch:
            break
        for row in batch:
            for index, value in enumerate(row):
                if index < len(widest) and isinstance(value, (int, float, Decimal)):
                    widest[index] = max(widest[index], shown_places(value, money=money[index]))
    return [places_from_widest(value) for value in widest]


def _column_places(batch: list[Any], columns: list[str]) -> list[int]:
    """خانات كل عمود من أول دفعة من الصفوف.

    العمود اللي فيه كسور بياخد خاناته (وبحد أدنى خانتين)، والعمود اللي كله
    أعداد صحيحة بياخد صفر خانات مع فاصل آلاف. القرار للعمود كله، فمش ممكن
    رقمين بصيغتين في نفس العمود.
    """
    from omni.branding.money import is_money
    from omni.format.numbers import column_places

    places: list[int] = []
    for column, name in enumerate(columns):
        values = [
            row[column]
            for row in batch
            if column < len(row) and isinstance(row[column], (int, float, Decimal))
        ]
        # اسم العمود هو اللي بيقول فلوس ولا لأ (نفس قاعدة البرنامج)، مش نوع
        # القيمة: عمود معدّل 0.0035 لازم يبان 0.0035، وعمود مبلغ بياخد خانتين.
        places.append(column_places(values, money=is_money("", name)))
    return places


def _places_at(places: list[int], column: int) -> int:
    """خانات عمود، ولو الصف أقصر من الهيدر بترجع صفر بدل ما تقع."""
    return places[column] if column < len(places) else 0


def _write_cells(
    worksheet: Any,
    row_index: int,
    row: Any,
    formats: dict[str, Any],
    *,
    places: list[int],
    number_format: Any,
) -> None:
    """Write one row, choosing the writer from the Python type of each value.

    ``Worksheet.write_row`` routes every cell through a generic ``write`` that
    tests each string for a URL, a formula and a number. That is the largest
    cost of an export (about 4 us a cell), and it also turned a text cell that
    happened to start with ``=`` into a formula. Here text is written as text,
    numbers as numbers with a money format, dates as dates with a date format.
    """
    write_string = worksheet.write_string
    write_number = worksheet.write_number
    for column, value in enumerate(row):
        kind = type(value)
        if kind is str:
            if value:
                write_string(row_index, column, value)
        elif value is None:
            continue
        elif kind is int:
            # العدد الصحيح كان بياخد General: 1,234,567 تظهر بلا فواصل.
            write_number(row_index, column, value, number_format(_places_at(places, column)))
        elif kind is Decimal or kind is float:
            number = float(value)
            if number != number or number in (_INF, -_INF):  # noqa: PLR0124 - NaN check
                worksheet.write(row_index, column, value)
            else:
                write_number(row_index, column, number, number_format(_places_at(places, column)))
        elif kind is date:
            worksheet.write_datetime(row_index, column, value, formats["date"])
        elif kind is datetime:
            worksheet.write_datetime(row_index, column, value, formats["datetime"])
        else:
            worksheet.write(row_index, column, value)


def _new_sheet(
    workbook: Any,
    index: int,
    columns: list[str],
    title: str,
    formats: dict[str, Any],
    *,
    right_to_left: bool = True,
) -> Any:
    """Create the next worksheet and write its header row."""
    name = "data" if index == 0 else f"data {index + 1}"
    worksheet = workbook.add_worksheet(name)
    if right_to_left:
        # ملف عربي من غير علامة RTL بيفتح من الشمال، والعنوان اللي في A1
        # بيقعد على شمال الشاشة في ملف بيتقري من اليمين.
        worksheet.right_to_left()
    header_row = 0
    if index == 0 and title:
        worksheet.write(0, 0, title, formats["title"])
        worksheet.write_row(1, 0, columns, formats["header"])
        worksheet.freeze_panes(2, 0)
        header_row = 1
    else:
        worksheet.write_row(0, 0, columns, formats["header"])
        worksheet.freeze_panes(1, 0)
    # رؤوس الأعمدة بتتكرر على كل صفحة مطبوعة، مش أول صفحة بس.
    worksheet.repeat_rows(header_row)
    worksheet.set_column(0, max(0, len(columns) - 1), 18)
    return worksheet


def export_rows(
    connection: Any,
    table: str,
    target: str | Path,
    *,
    columns: list[str] | None = None,
    **options: Any,
) -> ExportResult:
    """Export one table (or the columns named) to a workbook."""
    from omni.commercial.guards import require_export

    require_export()
    projection = ", ".join(identifier(name) for name in columns) if columns else "*"
    return export_query(
        connection, f"SELECT {projection} FROM {identifier(table)}", target, **options
    )
