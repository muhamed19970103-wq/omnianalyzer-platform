"""A direct OOXML writer for large exports.

``xlsx_stream.export_query`` goes through xlsxwriter, which spends about four
microseconds a cell on dispatch, escaping and bookkeeping that a table export
does not need. This writer streams the worksheet XML straight into the zip, one
batch at a time, so the memory stays flat and the per-cell cost is a string
format. It is opt-in (``writer="direct"`` or ``OMNI_XLSX_WRITER=direct``); the
xlsxwriter path is untouched and stays the default.

What the file holds, so a reader can check it against the other writer:

* text is text, always (a value that starts with ``=`` is not a formula);
* money (``Decimal``/``float``) carries ``#,##0.00``, integers carry none;
* dates carry ``yyyy-mm-dd`` and timestamps ``yyyy-mm-dd hh:mm:ss``; a date
  before 1900-03-01 is written as ISO text because Excel's serial numbers
  cannot hold it correctly;
* empty cells are not written; NaN and infinity become the ``#NUM!`` error;
* text over Excel's 32,767-character cell limit is cut at the limit.
"""

from __future__ import annotations

import re
import time
import zipfile
from datetime import date, datetime
from datetime import time as dtime
from decimal import Decimal
from pathlib import Path
from typing import Any, Final

from omni.format.numbers import MAX_EXACT_PLACES, places_from_widest, shown_places

_EPOCH: Final[date] = date(1899, 12, 30)
_FIRST_SERIAL_DATE: Final[date] = date(1900, 3, 1)
_MAX_TEXT: Final[int] = 32_767
_DAY: Final[float] = 86_400.0

# anything inside text that XML cannot carry as is, or that Excel would decode
_NEEDS_ESCAPE = re.compile(
    r"[&<>\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]|_x[0-9A-Fa-f]{4}_"
)

_NS = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
_STYLE_TEXT, _STYLE_HEADER, _STYLE_TITLE = 0, 1, 2

#: صيغة رقم لكل عدد خانات عشرية في العمود، بدل "#,##0.00" واحدة للكل:
#: العمود اللي فيه 0.0035 كان بيتعرض 0.00، والعدد الصحيح كان بلا فواصل.
#: السقف هو سقف قاعدة الأرقام نفسها، مش ٤: الكاتب ده كان بيقصّ 0.0000123 على
#: أربع خانات (صفر كدّاب) بينما xlsxwriter بيكتب ست.
_STYLE_NUMBERS: dict[int, int] = {places: 3 + places for places in range(MAX_EXACT_PLACES + 1)}
_STYLE_DATE = 3 + MAX_EXACT_PLACES + 1
_STYLE_DATETIME = _STYLE_DATE + 1


def _style_for(places: int) -> int:
    """The cell style for a value in a column that needs ``places`` decimals."""
    return _STYLE_NUMBERS[min(max(places, 0), MAX_EXACT_PLACES)]


def _escape_match(match: re.Match[str]) -> str:
    text = match.group(0)
    if text == "&":
        return "&amp;"
    if text == "<":
        return "&lt;"
    if text == ">":
        return "&gt;"
    if text.startswith("_x"):
        return "_x005F_" + text[1:]
    if text in ("\ufffe", "\uffff") or "\ud800" <= text <= "\udfff":
        return ""
    return f"_x{ord(text):04X}_"


def _text(value: str) -> str:
    if len(value) > _MAX_TEXT:
        value = value[:_MAX_TEXT]
    if _NEEDS_ESCAPE.search(value):
        value = _NEEDS_ESCAPE.sub(_escape_match, value)
    return value


def _inline(ref: str, value: str, style: int = 0) -> str:
    body = _text(value)
    keep = ' xml:space="preserve"' if (value[0] <= " " or value[-1] <= " " or "  " in value) else ""
    suffix = f' s="{style}"' if style else ""
    return f'<c r="{ref}"{suffix} t="inlineStr"><is><t{keep}>{body}</t></is></c>'


def _column_letters(count: int) -> list[str]:
    letters: list[str] = []
    for index in range(count):
        number = index + 1
        name = ""
        while number:
            number, remainder = divmod(number - 1, 26)
            name = chr(65 + remainder) + name
        letters.append(name)
    return letters


def _plain(value: float | Decimal) -> str:
    """A number as plain decimal notation, which is what a cell value may be.

    ``repr`` of a float and ``str`` of a Decimal both fall back to exponent
    notation past a certain size: 1e+20, 1.5e-07, 1.23E+3. A cell value is a
    decimal string, so the same number is written out in full instead.
    """
    return format(Decimal(repr(value)) if isinstance(value, float) else value, "f")


def _cell(ref: str, value: Any, places: int = 0) -> str:
    """One data cell, empty string when nothing should be written."""
    kind = type(value)
    if kind is str:
        return _inline(ref, value) if value else ""
    if value is None:
        return ""
    if kind is int:
        return f'<c r="{ref}" s="{_style_for(places)}"><v>{value}</v></c>'
    if kind is Decimal:
        if not value.is_finite():
            return f'<c r="{ref}" t="e"><v>#NUM!</v></c>'
        return f'<c r="{ref}" s="{_style_for(places)}"><v>{_plain(value)}</v></c>'
    if kind is float:
        if value != value or value in (float("inf"), float("-inf")):
            return f'<c r="{ref}" t="e"><v>#NUM!</v></c>'
        return f'<c r="{ref}" s="{_style_for(places)}"><v>{_plain(value)}</v></c>'
    if kind is bool:
        return f'<c r="{ref}" t="b"><v>{int(value)}</v></c>'
    if kind is date:
        if value < _FIRST_SERIAL_DATE:
            return _inline(ref, value.isoformat())
        return f'<c r="{ref}" s="{_STYLE_DATE}"><v>{(value - _EPOCH).days}</v></c>'
    if kind is datetime:
        naive = value.replace(tzinfo=None)
        if naive.date() < _FIRST_SERIAL_DATE:
            return _inline(ref, naive.isoformat(sep=" "))
        seconds = naive.hour * 3600 + naive.minute * 60 + naive.second + naive.microsecond / 1e6
        serial = (naive.date() - _EPOCH).days + seconds / _DAY
        return f'<c r="{ref}" s="{_STYLE_DATETIME}"><v>{_plain(serial)}</v></c>'
    if kind is dtime:
        seconds = value.hour * 3600 + value.minute * 60 + value.second + value.microsecond / 1e6
        return f'<c r="{ref}" s="{_STYLE_DATETIME}"><v>{_plain(seconds / _DAY)}</v></c>'
    text = str(value)
    return _inline(ref, text) if text else ""


def _number_formats() -> tuple[str, str]:
    """The number formats and their cell styles, one per decimal count.

    ``MAX_EXACT_PLACES`` of them: the writer used to stop at four and printed
    0.0000123 as 0.0000, a false zero, while the xlsxwriter path wrote six.
    """
    formats = "".join(
        f'<numFmt numFmtId="{166 + places}" formatCode="#,##0{"." + "0" * places if places else ""}"/>'
        for places in range(MAX_EXACT_PLACES + 1)
    )
    styles = "".join(
        f'<xf numFmtId="{166 + places}" fontId="0" fillId="0" borderId="0" xfId="0" '
        'applyNumberFormat="1"/>'
        for places in range(MAX_EXACT_PLACES + 1)
    )
    return formats, styles


_NUM_FMTS, _NUMBER_XFS = _number_formats()

_STYLES = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    f"<styleSheet {_NS}>"
    f'<numFmts count="{MAX_EXACT_PLACES + 3}">'
    '<numFmt numFmtId="164" formatCode="yyyy-mm-dd"/>'
    '<numFmt numFmtId="165" formatCode="yyyy-mm-dd hh:mm:ss"/>'
    f"{_NUM_FMTS}</numFmts>"
    '<fonts count="3"><font><sz val="11"/><name val="Calibri"/></font>'
    '<font><b/><sz val="11"/><name val="Calibri"/></font>'
    '<font><b/><sz val="14"/><name val="Calibri"/></font></fonts>'
    '<fills count="2"><fill><patternFill patternType="none"/></fill>'
    '<fill><patternFill patternType="gray125"/></fill></fills>'
    '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
    '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
    f'<cellXfs count="{MAX_EXACT_PLACES + 5}">'
    '<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
    '<xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="0" applyFont="1"/>'
    '<xf numFmtId="0" fontId="2" fillId="0" borderId="0" xfId="0" applyFont="1"/>'
    f"{_NUMBER_XFS}"
    '<xf numFmtId="164" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/>'
    '<xf numFmtId="165" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/>'
    "</cellXfs>"
    '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>'
    "</styleSheet>"
)


def _whole_column_places(
    connection: Any, sql: str, params: Any, batch_rows: int, columns: list[str]
) -> list[int]:
    """خانات كل عمود من كل صفوفه، مش من أول دفعة.

    نفس قاعدة ``xlsx_stream._whole_column_places``: العمود اللي أول ٥٠٬٠٠٠ صف
    فيه أعداد صحيحة وآخره 0.5 كان بياخد صفر خانات والخلية الأخيرة بتتعرض 1.
    """
    from omni.branding.money import is_money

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
    """خانات كل عمود من أول دفعة: صيغة واحدة لخانات العمود كله."""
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


def _sheet_head(columns: int, titled: bool, first: bool, *, right_to_left: bool = True) -> str:
    frozen = 2 if titled else 1
    selected = ' tabSelected="1"' if first else ""
    # ملف عربي من غير علامة RTL بيفتح من الشمال، والورقة اللي بتتقري من اليمين
    # لازم الشيت نفسه يقول كده.
    direction = ' rightToLeft="1"' if right_to_left else ""
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<worksheet {_NS}><sheetViews><sheetView{selected}{direction} workbookViewId="0">'
        f'<pane ySplit="{frozen}" topLeftCell="A{frozen + 1}" activePane="bottomLeft" state="frozen"/>'
        '<selection pane="bottomLeft"/></sheetView></sheetViews>'
        '<sheetFormatPr defaultRowHeight="15"/>'
        f'<cols><col min="1" max="{max(1, columns)}" width="18" customWidth="1"/></cols><sheetData>'
    )


def _sheet_name(index: int) -> str:
    return "data" if index == 0 else f"data {index + 1}"


def _package_parts(sheets: int, titled: bool = False) -> dict[str, str]:
    overrides = "".join(
        f'<Override PartName="/xl/worksheets/sheet{n}.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        for n in range(1, sheets + 1)
    )
    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/xl/workbook.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
        '<Override PartName="/xl/styles.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
        f"{overrides}</Types>"
    )
    root_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
        'Target="xl/workbook.xml"/></Relationships>'
    )
    names = "".join(
        f'<sheet name="{_sheet_name(n)}" sheetId="{n + 1}" r:id="rId{n + 1}"/>'
        for n in range(sheets)
    )
    # رؤوس الأعمدة بتتكرر على كل صفحة مطبوعة، مش أول صفحة بس.
    titles = "".join(
        f'<definedName name="_xlnm.Print_Titles" localSheetId="{n}">'
        f"'{_sheet_name(n)}'!${2 if (n == 0 and titled) else 1}:"
        f"${2 if (n == 0 and titled) else 1}</definedName>"
        for n in range(sheets)
    )
    workbook = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<workbook {_NS} xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        f"<bookViews><workbookView/></bookViews><sheets>{names}</sheets>"
        f"<definedNames>{titles}</definedNames></workbook>"
    )
    relations = "".join(
        f'<Relationship Id="rId{n}" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
        f'Target="worksheets/sheet{n}.xml"/>'
        for n in range(1, sheets + 1)
    )
    workbook_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        f"{relations}"
        f'<Relationship Id="rId{sheets + 1}" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" '
        'Target="styles.xml"/></Relationships>'
    )
    return {
        "[Content_Types].xml": content_types,
        "_rels/.rels": root_rels,
        "xl/workbook.xml": workbook,
        "xl/_rels/workbook.xml.rels": workbook_rels,
        "xl/styles.xml": _STYLES,
    }


def export_query_direct(
    connection: Any,
    sql: str,
    target: str | Path,
    *,
    title: str = "",
    params: Any = None,
    batch_rows: int = 50_000,
    cancellation: Any = None,
    max_rows: int | None = None,
    max_sheet_rows: int = 1_048_576,
    result_factory: Any = None,
    error_factory: Any = None,
    right_to_left: bool = True,
) -> Any:
    """Stream ``sql`` into a workbook, splitting sheets at ``max_sheet_rows``.

    ``result_factory`` and ``error_factory`` come from ``xlsx_stream`` so the two
    writers return the same ``ExportResult`` and raise the same ``ExportError``.
    """
    target = Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    started = time.perf_counter()
    rows_written = 0
    sheets = 0
    truncated_at = 0
    next_row = 0
    sheet_stream: Any = None
    archive = zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED, compresslevel=3, allowZip64=True)
    try:
        cursor = connection.execute(sql, params) if params is not None else connection.execute(sql)
        columns = [str(description[0]) for description in cursor.description or []]
        if not columns:
            raise error_factory("the query returned no columns to export")
        letters = _column_letters(len(columns))
        titled = bool(title)

        places: list[int] = _whole_column_places(connection, sql, params, batch_rows, columns)
        # نفس الاستعلام تاني للكتابة: الخانات اتحسبت من كل الصفوف فوق.
        cursor = connection.execute(sql, params) if params is not None else connection.execute(sql)

        def open_sheet() -> Any:
            nonlocal sheets, next_row
            if sheet_stream is not None:
                sheet_stream.write(b"</sheetData></worksheet>")
                sheet_stream.close()
            sheets += 1
            stream = archive.open(f"xl/worksheets/sheet{sheets}.xml", "w", force_zip64=True)
            first_titled = sheets == 1 and titled
            stream.write(
                _sheet_head(
                    len(columns), first_titled, sheets == 1, right_to_left=right_to_left
                ).encode("utf-8")
            )
            row_number = 1
            if first_titled:
                stream.write(
                    f'<row r="1">{_inline("A1", title, _STYLE_TITLE)}</row>'.encode("utf-8")
                )
                row_number = 2
            header = "".join(
                _inline(f"{letters[i]}{row_number}", name, _STYLE_HEADER) if name else ""
                for i, name in enumerate(columns)
            )
            stream.write(f'<row r="{row_number}">{header}</row>'.encode("utf-8"))
            next_row = row_number
            return stream

        while True:
            batch = cursor.fetchmany(batch_rows)
            if not batch:
                break
            parts: list[str] = []
            for row in batch:
                if sheet_stream is None or next_row >= max_sheet_rows:
                    if parts:
                        sheet_stream.write("".join(parts).encode("utf-8"))
                        parts = []
                    sheet_stream = open_sheet()
                next_row += 1
                cells = "".join(
                    [
                        _cell(f"{letters[i]}{next_row}", v, _places_at(places, i))
                        for i, v in enumerate(row)
                    ]
                )
                parts.append(f'<row r="{next_row}">{cells}</row>')
                rows_written += 1
                if max_rows is not None and rows_written >= max_rows:
                    truncated_at = rows_written
                    break
            if parts:
                sheet_stream.write("".join(parts).encode("utf-8"))
            if cancellation is not None:
                cancellation.checkpoint()
            if truncated_at:
                break
        if sheet_stream is None:
            sheet_stream = open_sheet()
        sheet_stream.write(b"</sheetData></worksheet>")
        sheet_stream.close()
        sheet_stream = None
        for name, body in _package_parts(sheets, titled).items():
            archive.writestr(name, body.encode("utf-8"))
    finally:
        if sheet_stream is not None:
            sheet_stream.close()
        archive.close()
    return result_factory(
        path=target,
        rows=rows_written,
        sheets=max(1, sheets),
        bytes=target.stat().st_size,
        seconds=time.perf_counter() - started,
        truncated_at=truncated_at,
    )
