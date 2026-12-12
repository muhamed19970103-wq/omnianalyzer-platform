"""Reading a file's shape before it enters the project, and loading it after.

The screen asks this module three questions: what kind of file is this, what
does it hold, and what will loading it create. Every answer comes from the
engine the matching phase already delivered, never from a second reader written
here:

* delimited text streams through :mod:`omni.ingest.streaming`, so a five
  million row file never has to fit in memory;
* workbooks go through the Phase 3 ingestion engine (``omni.ingest``), which is
  calamine-based and reports what it found;
* PDF goes through :mod:`omni.extract.pdf`, Word and PowerPoint through
  :mod:`omni.readers`, structured files through :mod:`omni.readers.structured`,
  mail through :mod:`omni.readers.mail`, and SQLite through the read-only
  connector of :mod:`omni.connectors.sql`.

Nothing here imports Qt.
"""

from __future__ import annotations

import csv
import io
import re
import tempfile
import zipfile
from collections.abc import Callable, Iterable, Iterator, Sequence
from dataclasses import dataclass, field, replace
from decimal import Decimal
from pathlib import Path
from typing import Any, Final

import duckdb
import openpyxl
import pyarrow as pa
import pyarrow.parquet as pq

from omni.branding.counts import count_of
from omni.connectors.sql import SqliteConnector
from omni.core.exceptions import OmniError, OmniValueError
from omni.extract.pdf import has_text_layer, open_document, page_words
from omni.imports.quality import check_rows
from omni.imports.statement import STATEMENT_COLUMNS, read_statement_table
from omni.ingest import IngestOptions, ingest
from omni.ingest.encoding import EncodingGuess, detect_encoding
from omni.ingest.readers import iter_text_rows
from omni.ingest.streaming import StreamError, stream_text_to_arrow
from omni.normalization.numbers import read_number
from omni.plugins import extensions as plugin_extensions
from omni.readers import isolate, read_docx, read_pptx
from omni.readers.dxf import Drawing, read_dxf
from omni.readers.mail import read_eml
from omni.readers.measurement import Channel, Measurement, read_measurement_csv
from omni.readers.msg import read_msg
from omni.readers.structured import read_generic_xml, read_structured
from omni.storage import columnar
from omni.storage.budget import MemoryBudget
from omni.storage.columnar import MAX_MONEY_SCALE

#: The file kinds the import screen accepts today, by suffix.
SUPPORTED_KINDS: dict[str, str] = {
    ".csv": "csv",
    ".tsv": "tsv",
    ".txt": "csv",
    ".xlsx": "xlsx",
    ".xlsm": "xlsx",
    ".xlsb": "xlsb",
    ".xls": "xls",
    ".ods": "ods",
    ".parquet": "parquet",
    ".pdf": "pdf",
    ".docx": "docx",
    ".pptx": "pptx",
    ".json": "json",
    ".xml": "xml",
    ".eml": "eml",
    ".msg": "msg",
    ".sqlite": "sqlite",
    ".sqlite3": "sqlite",
    ".db": "sqlite",
    ".png": "image",
    ".jpg": "image",
    ".jpeg": "image",
    ".tif": "image",
    ".tiff": "image",
    ".bmp": "image",
    ".webp": "image",
    # كشف بنك: OFX من بوابة البنك، MT940 من الخدمات المصرفية، وكامت XML.
    ".ofx": "statement",
    ".qfx": "statement",
    ".mt940": "statement",
    ".sta": "statement",
    ".camt": "statement",
    # رسم هندسي: DXF بس. الـDWG ليه رسالة بخطوات التحويل مش امتداد مدعوم.
    ".dxf": "dxf",
}

#: صيغ الكشف: بتتقرا بكائن كشف، وبتتحول لجدول قبل ما تدخل المشروع.
STATEMENT_KINDS = frozenset({"statement"})

#: أوائل الملفات اللي بتقول إنه كشف، حتى لو الامتداد بيقول XML.
_STATEMENT_MARKERS = ("ofxheader", "<ofx", "urn:iso:std:iso:20022")

TEXT_KINDS = frozenset({"csv", "tsv"})
WORKBOOK_KINDS = frozenset({"xlsx", "xlsb", "xls", "ods"})
DOCUMENT_KINDS = frozenset({"pdf", "docx", "pptx"})
MAIL_KINDS = frozenset({"eml", "msg"})
IMAGE_KINDS = frozenset({"image"})
#: رسم هندسي: بيتقرا لجدول كميات (طبقة × نوع × عدد)، مش لصفوف بيانات.
DXF_KINDS = frozenset({"dxf"})
#: Suffixes that are images but need a decoder this build does not ship.
PHONE_PHOTO_SUFFIXES = frozenset({".heic", ".heif"})


def _ident(name: str) -> str:
    """Quote a table or column name for SQL, refusing a name that cannot be one.

    The name comes from the user, so it is never pasted in raw: a double quote
    or a line break is refused outright, and everything else is quoted.
    """
    if not name.strip() or '"' in name or "\n" in name or "\r" in name:
        raise OmniValueError(f"اسم غير صالح: {name!r}", code="OMNI-IO-004", context={"name": name})
    return f'"{name}"'


PREVIEW_ROWS = 20
SNIFF_BYTES = 8192
SAMPLE_LINES = 5
BATCH_ROWS = 100_000


@dataclass(frozen=True)
class ImportRequest:
    """What the user asked to bring in, and how."""

    path: Path
    table_name: str
    sheet: str | None = None
    delimiter: str | None = None
    encoding: str | None = None
    header_row: int = 0

    def as_dict(self) -> dict[str, Any]:
        """The request as plain data, for a log or a saved recipe."""
        return {
            "path": str(self.path),
            "table_name": self.table_name,
            "sheet": self.sheet,
            "delimiter": self.delimiter,
            "encoding": self.encoding or "تلقائي",
            "header_row": self.header_row,
        }


@dataclass(frozen=True)
class ImportPreview:
    """What the file holds, in plain data the screen can draw."""

    kind: str
    source: str
    columns: tuple[str, ...] = ()
    rows: tuple[tuple[Any, ...], ...] = ()
    row_count: int = 0
    delimiter: str | None = None
    sheet: str | None = None
    sheets: tuple[str, ...] = ()
    notes: tuple[str, ...] = field(default_factory=tuple)

    def as_dict(self) -> dict[str, Any]:
        """The preview as plain data."""
        return {
            "kind": self.kind,
            "source": self.source,
            "columns": list(self.columns),
            "rows": [list(row) for row in self.rows],
            "row_count": self.row_count,
            "delimiter": self.delimiter,
            "sheet": self.sheet,
            "sheets": list(self.sheets),
            "notes": list(self.notes),
        }


#: Suffixes that say "some text" and nothing more, so the bytes get a say.
GENERIC_SUFFIXES = frozenset({".txt", ".dat", ".log", ""})

SNIFF_KIND_BYTES = 4096


def _sniff_kind(path: Path) -> str | None:  # noqa: PLR0911 - one return per signature
    """The kind the first bytes name, for a file whose suffix does not say.

    A suffix is a claim, not evidence: a database export arrives as ``.dat``, a
    JSON payload as ``.txt``, and a file can arrive with no extension at all.
    Only magic numbers and unmistakable first characters are used here, so a
    wrong guess cannot turn a readable file into a different reader.
    """
    try:
        with path.open("rb") as handle:
            head = handle.read(SNIFF_KIND_BYTES)
    except OSError:
        return None
    if not head:
        return None
    if head.startswith(b"%PDF-"):
        return "pdf"
    if head.startswith(b"SQLite format 3\x00"):
        return "sqlite"
    if head.startswith(b"PAR1"):
        return "parquet"
    if head.startswith(b"PK\x03\x04"):
        return _sniff_zip(path)
    text = head.decode("utf-8", errors="ignore").lstrip("\ufeff \t\r\n")
    lowered = text.lower()
    if any(marker in lowered for marker in _STATEMENT_MARKERS):
        # كامت ملف XML، فامتداده `.xml` بيوديه لقارئ XML العام. المحتوى بيقول
        # إنه كشف، والمحتوى أقوى من الامتداد.
        return "statement"
    if text.startswith("<?xml") or (text.startswith("<") and ">" in text):
        return "xml"
    if text.startswith("{") or text.startswith("["):
        return "json"
    first_line = text.split("\n", 1)[0]
    if "\n" in text and any(sep in first_line for sep in (",", ";", "\t", "|")):
        return "csv"
    return None


def _sniff_zip(path: Path) -> str | None:
    """Tell the office formats apart by the folders a workbook or deck carries."""
    try:
        with zipfile.ZipFile(path) as archive:
            names = archive.namelist()
    except zipfile.BadZipFile:
        return None
    if any(name.startswith("xl/") for name in names):
        return "xlsx"
    if any(name.startswith("word/") for name in names):
        return "docx"
    if any(name.startswith("ppt/") for name in names):
        return "pptx"
    return None


def detect_kind(path: Path | str) -> str:
    """The kind of file this suffix names, refusing anything undeclared.

    A suffix this build does not read may still be claimed by a format plugin;
    the kind then comes back as ``plugin:<id>`` so the rest of this module knows
    to ask the plugin rather than a built-in reader. The built-in table is asked
    first, so a built-in kind always wins its own suffix and a plugin answers
    only for the suffixes this build does not know.
    """
    target = Path(path)
    suffix = target.suffix.lower()
    kind = SUPPORTED_KINDS.get(suffix)
    if kind is None:
        kind = plugin_extensions.kind_for_suffix(suffix)
    if kind is None or suffix in GENERIC_SUFFIXES:
        kind = _sniff_kind(target) or kind
    elif kind == "xml" and _sniff_kind(target) == "statement":
        kind = "statement"
    if kind is None and suffix in PHONE_PHOTO_SUFFIXES:
        # Said plainly: this is the format an iPhone writes, it needs a decoder this
        # build does not ship, and the user can act on it in one step.
        raise OmniValueError(
            "صيغة غير مدعومة: "
            f"{suffix} — صور الآيفون بصيغة HEIC مش مدعومة في النسخة دي؛ "
            "حوّلها إلى JPG من الهاتف أو من تطبيق الصور وافتحها تاني",
            code="OMNI-IO-015",
            context={"suffix": suffix, "path": str(target)},
        )
    if kind is None:
        # A refusal with a code, not a bare ValueError: the screen has to be able to
        # tell "this file is not supported" from a bug in the program.
        raise OmniValueError(
            f"صيغة غير مدعومة: {target.suffix or 'بلا امتداد'} — المدعوم: "
            + ", ".join(sorted(set(SUPPORTED_KINDS))),
            code="OMNI-IO-003",
            context={"suffix": suffix, "path": str(target)},
        )
    return kind


def _plugin_id(kind: str) -> str:
    """The plugin id behind a ``plugin:<id>`` kind."""
    return kind[len(plugin_extensions.PLUGIN_KIND_PREFIX) :]


ENCODING_SAMPLE = 65536


def resolved_encoding(request: ImportRequest) -> EncodingGuess:
    """The encoding a text file will be read with.

    The user's own choice wins outright. Otherwise the bytes decide, through the
    Phase 3 detector: a Windows Arabic export is cp1256 far more often than it is
    UTF-8, and reading it as UTF-8 turns every Arabic letter into a replacement
    mark without raising anything.
    """
    if request.encoding:
        return EncodingGuess(encoding=request.encoding, confidence=1.0, method="user")
    return detect_encoding(_head_bytes(request.path))


def _head_bytes(path: Path) -> bytes:
    """The first bytes of a file, enough for the detector to decide."""
    with path.open("rb") as handle:
        return handle.read(ENCODING_SAMPLE)


def _detect_path_encoding(path: Path) -> str:
    """The detected encoding of a file, for callers that hold only its path."""
    return detect_encoding(_head_bytes(path)).encoding


def _encoding_note(guess: EncodingGuess) -> str:
    """One Arabic line naming the encoding and how it was decided."""
    if guess.method == "user":
        return f"الترميز: {guess.encoding} (اختيارك)"
    return f"الترميز: {guess.encoding} (تلقائي، ثقة {round(guess.confidence * 100)}%)"


def _encoding_warning(path: Path, encoding: str) -> str | None:
    """A warning when the chosen encoding leaves bytes it cannot read.

    The user's choice wins: refusing would block a file they know better than the
    program does. Silence is worse than either, though, because replacement
    characters look like the program broke the Arabic. So the file loads, and one
    line says how much of it did not decode and which encoding would read it.
    """
    head = _head_bytes(path)
    decoded = head.decode(encoding, errors="replace")
    if not decoded:
        return None
    broken = decoded.count("\ufffd")
    if broken == 0:
        return None
    share = round(broken / len(decoded) * 100)
    suggestion = detect_encoding(head).encoding
    if suggestion == encoding:
        return (
            f"تحذير: الملف اتقرا بترميز {encoding} اللي اخترته، وفيه {share}% بايتات "
            "مش قابلة للفك — راجع البيانات قبل ما تستوردها"
        )
    return (
        f"تحذير: الملف اتقرا بترميز {encoding} اللي اخترته، وفيه {share}% بايتات "
        f"مش قابلة للفك. جرّب {suggestion}؟"
    )


def sniff_delimiter(path: Path, encoding: str | None = None) -> str:
    """Guess the separator of a delimited file from its first bytes."""
    chosen = encoding or _detect_path_encoding(path)
    with path.open(encoding=chosen, errors="replace") as handle:
        sample = handle.read(SNIFF_BYTES)
    try:
        return csv.Sniffer().sniff(sample, delimiters=",;\t|").delimiter
    except csv.Error:
        return "\t" if "\t" in sample else ","


def _decimal_hint(values: Iterable[Any]) -> str | None:
    """الفاصل العشري للعمود كله، مرة واحدة، بنفس قاعدة الجدول.

    القرار على العمود مش على الخلية: عمود فيه «48,5678» و«50,1234» كان المعاينة
    فيه بتقراه 48.5678 والجدول بيدخله 485678 — نفس الملف برقمين. القاعدة هنا
    مطابقة لقاعدة `storage/columnar.py`:

    - الفاصلتين في نفس القيمة: الأيمن هو العشري، والقرار لكل قيمة (``None``).
    - فاصلة لوحدها وبعدها ١–٢ منزلة: عشرية (``","``)، وإلا فهي آلاف.
    - نقطة لوحدها: عشرية (``"."``).
    - الشكلين في نفس العمود: ``None`` — كل قيمة بتتقرا بقاعدتها.
    """
    comma_tails: set[int] = set()
    point_tails: set[int] = set()
    both = False
    for value in values:
        if not isinstance(value, str):
            continue
        text = value.strip()
        if not text:
            continue
        # الأقواس وعلامة السالب مش منازل: «(1,234)» فاصلة آلاف فيها، مش عشرية.
        # من غير الشيل ده كان القوس بيتحسب منزلة رابعة، فـ«234)» تلاتة؟ لأ، أربعة.
        if text.startswith("(") and text.endswith(")"):
            text = text[1:-1]
        if text[:1] in ("+", "-"):
            text = text[1:]
        has_comma, has_point = "," in text, "." in text
        if has_comma and has_point:
            both = True
            continue
        if has_comma:
            comma_tails.add(len(text) - text.rfind(",") - 1)
        elif has_point:
            point_tails.add(len(text) - text.rfind(".") - 1)
    if both or (comma_tails and point_tails):
        return None
    if comma_tails:
        # تلاتة بالظبط هي الحالة الوحيدة اللي الفاصلة فيها آلاف (1,234). أقل من
        # كده أو أكتر من كده مش مجموعة آلاف صحيحة، فالفاصلة عشرية: «48,5678»
        # بقت 48.5678 و«900,00» 900.00.
        return "." if comma_tails == {_THOUSANDS_TAIL} else ","
    if point_tails:
        return "."
    return None


#: عدد المنازل اللي بيساوي مجموعة آلاف واحدة (1,234).
_THOUSANDS_TAIL = 3


def _coerce(value: Any, decimal_hint: str | None = None) -> Any:
    """Read a text field the way the product reads it: a number stays a number.

    ``int()`` then ``float()`` made 12.5 a binary float inside a money column, and
    left «1,234.50», «1.000,25» and «(120.00)» as text because none of them is what
    ``float`` accepts. The product already has a reader that knows thousands
    separators, the European order, parentheses for a negative and Arabic-Indic
    digits, and it reads an amount exactly; the preview goes through it.
    """
    if not isinstance(value, str):
        return value
    text = value.strip()
    if text == "":
        return ""
    if text.isascii() and text.isdigit():
        # A plain run of digits is the one reading the full reader cannot improve on,
        # and it is most of what a wide file holds: 400,000 such cells cost 3.3 s
        # through the reader and 0.2 s here, on a preview the user waits for.
        return Decimal(text)
    reading = read_number(text, decimal_hint=decimal_hint)
    if reading.value is None or reading.percent:
        return value
    return reading.value


def _line_count(path: Path, encoding: str | None = None) -> int:
    """How many data lines a text file holds, without loading it."""
    chosen = encoding or _detect_path_encoding(path)
    with path.open(encoding=chosen, errors="replace") as handle:
        return sum(1 for _ in handle)


def _text_rows(request: ImportRequest, limit: int | None) -> Iterator[list[Any]]:
    """Rows of a delimited file, streamed through the Phase 3 reader."""
    encoding = resolved_encoding(request).encoding
    with request.path.open("rb") as binary:
        stream = io.TextIOWrapper(binary, encoding=encoding, errors="replace", newline="")
        for index, row in enumerate(iter_text_rows(stream, delimiter=request.delimiter)):
            if limit is not None and index > limit + request.header_row:
                break
            yield row


def _preview_text(request: ImportRequest, limit: int) -> ImportPreview:
    """Preview a delimited file without holding more than a few rows."""
    guess = resolved_encoding(request)
    delimiter = request.delimiter or sniff_delimiter(request.path, guess.encoding)
    rows: list[list[Any]] = []
    for index, row in enumerate(_text_rows(request, limit)):
        if index < request.header_row:
            continue
        rows.append(row)
        if len(rows) > limit:
            break
    columns = tuple(str(name) for name in rows[0]) if rows else ()
    body = rows[1 : limit + 1]
    hints = [
        _decimal_hint(row[index] for row in body if index < len(row))
        for index in range(len(columns))
    ]
    data = [
        tuple(
            _coerce(cell, hints[index] if index < len(hints) else None)
            for index, cell in enumerate(row)
        )
        for row in body
    ]
    notes = [f"الفاصل: {delimiter!r}", _encoding_note(guess)]
    if guess.method == "user":
        warning = _encoding_warning(request.path, guess.encoding)
        if warning:
            notes.append(warning)
    # A value like 1,234.50 written without quotes splits on the comma, so the row
    # arrives with more cells than the header has. Saying so is the whole point:
    # guessing that «1» and «234.50» are one amount would be inventing a number.
    for position, data_row in enumerate(data, start=1):
        if len(data_row) != len(columns):
            notes.append(
                f"الصف {position} فيه {len(data_row)} خلية والهيدر {len(columns)} — غالبًا قيمة "
                f"فيها فاصلة آلاف مش مقتبسة (زي 1,234.50) اتقسمت لعمودين. "
                f"صحّح الملف أو اقتبس القيمة."
            )
    row_count = max(_line_count(request.path, guess.encoding) - 1 - request.header_row, 0)
    if not data:
        notes.append("الملف بلا صفوف")
    return ImportPreview(
        kind=detect_kind(request.path),
        source=request.path.name,
        columns=columns,
        rows=tuple(data),
        row_count=row_count,
        delimiter=delimiter,
        sheet=None,
        notes=tuple(notes),
    )


def _workbook_rows(
    path: Path, limit: int | None, sheet: str | None = None
) -> tuple[tuple[str, ...], list[list[Any]], str, tuple[str, ...]]:
    """First rows of a workbook through the Phase 3 engine, with its sheet name."""
    options = IngestOptions(max_rows_per_sheet=None if limit is None else limit + 2)
    result = ingest(path, options=options)
    if not result.tables:
        raise OmniValueError("الملف بلا صفوف", code="OMNI-IO-005", context={"path": str(path)})
    chosen = [table for table in result.tables if table.sheet == sheet]
    table = chosen[0] if chosen else result.tables[0]
    frame = table.table.to_pydict()
    columns = tuple(str(key) for key in frame)
    rows = [list(values) for values in zip(*frame.values(), strict=False)] if frame else []
    names = tuple(dict.fromkeys(str(item.sheet) for item in result.tables if item.sheet))
    return columns, rows, table.sheet, names


def _workbook_row_count(path: Path, sheet: str | None) -> tuple[int, tuple[str, ...]]:
    """Count rows for the calamine formats, which have no cheap count here."""
    del path, sheet
    return 0, ("عدد الصفوف في هذا النوع يحتاج قراءة الورقة كاملة",)


def _count_sheet_rows(path: Path, worksheet: Any, fallback: int) -> int:
    """Count a sheet's rows by counting its row tags, without reading cells.

    A workbook written in streaming mode carries no dimension record, so the
    count cannot come from a declaration. One pass over the bytes of the sheet
    part answers it with no per-row objects: a 50,000-row sheet costs a scan of
    its tags, not 50,000 rows of values.
    """
    part = getattr(worksheet, "_worksheet_path", None)
    if not isinstance(part, str):
        return max(fallback - 1, 0)
    pattern = re.compile(rb"<row[\s/>]")
    rows = 0
    tail = b""
    try:
        with zipfile.ZipFile(path) as archive, archive.open(part) as stream:
            for chunk in iter(lambda: stream.read(1 << 20), b""):
                data = tail + chunk
                rows += len(pattern.findall(data))
                tail = data[-4:]
    except (KeyError, OSError, ValueError, zipfile.BadZipFile):
        return max(fallback - 1, 0)
    return max(rows - 1, fallback - 1, 0)


def _openpyxl_head(
    path: Path, sheet: str | None, limit: int
) -> tuple[tuple[str, ...], list[list[Any]], int, str, tuple[str, ...]]:
    """First rows and the row count of an xlsx sheet, bounded by ``limit``.

    The handle is opened here and closed by the block. ``load_workbook`` raises
    before it returns on a file it cannot read, and opening the file by name left
    its handle behind in that case, which on Windows keeps the file locked until
    the garbage collector runs.
    """
    with path.open("rb") as handle:
        workbook = openpyxl.load_workbook(handle, read_only=True, data_only=True)
        try:
            return _head_of_workbook(path, workbook, sheet, limit)
        finally:
            workbook.close()


def _head_of_workbook(
    path: Path, workbook: Any, sheet: str | None, limit: int
) -> tuple[tuple[str, ...], list[list[Any]], int, str, tuple[str, ...]]:
    """The first rows of the chosen sheet and its count, from an open workbook.

    The read stops one row past what the screen shows. Walking the rest to count
    it is what made a preview cost the whole sheet: 50,000 rows read to draw 20,
    and a 300,000-row bomb took 12.6 seconds. When the sheet is longer than the
    preview, the count comes from the dimension the sheet declares for itself,
    and never from the rows the reader did not touch.
    """
    names = list(workbook.sheetnames)
    chosen = sheet if sheet is not None and sheet in names else names[0]
    worksheet = workbook[chosen]
    head: list[list[Any]] = []
    total = 0
    for row in worksheet.iter_rows(values_only=True):
        total += 1
        if len(head) <= limit:
            head.append(list(row))
        if total > limit:
            break
    if total > limit:
        declared = int(getattr(worksheet, "max_row", 0) or 0)
        count = declared - 1 if declared > total else _count_sheet_rows(path, worksheet, total)
    else:
        count = max(total - 1, 0)
    return (
        tuple(str(name) for name in (head[0] if head else ())),
        head[1:],
        count,
        chosen,
        tuple(names),
    )


def _preview_workbook(request: ImportRequest, limit: int) -> ImportPreview:
    """Preview a workbook sheet without loading the whole file."""
    if request.path.suffix.lower() in {".xlsx", ".xlsm"}:
        columns, rows, count, sheet, sheets = _openpyxl_head(request.path, request.sheet, limit)
        return ImportPreview(
            kind=detect_kind(request.path),
            source=request.path.name,
            columns=columns,
            rows=tuple(tuple(row) for row in rows[:limit]),
            row_count=count,
            delimiter=None,
            sheet=sheet,
            sheets=sheets,
            notes=(f"الورقة: {sheet} من {len(sheets)} • قراءة تدريجية بدون تحميل المصنف",),
        )
    columns, rows, sheet, sheets = _workbook_rows(request.path, limit, request.sheet)
    count, notes = _workbook_row_count(request.path, request.sheet)
    return ImportPreview(
        kind=detect_kind(request.path),
        source=request.path.name,
        columns=columns,
        rows=tuple(tuple(row) for row in rows[:limit]),
        row_count=count or len(rows),
        delimiter=None,
        sheet=sheet,
        sheets=sheets,
        notes=notes or (f"الورقة: {sheet} من {len(sheets)}",),
    )


def _preview_parquet(request: ImportRequest, limit: int) -> ImportPreview:
    """Preview a parquet file from its footer, not from the whole file."""
    parquet = pq.ParquetFile(request.path)
    columns = tuple(str(name) for name in parquet.schema_arrow.names)
    head = next(parquet.iter_batches(batch_size=limit), None)
    rows: tuple[tuple[Any, ...], ...] = ()
    if head is not None:
        rows = tuple(tuple(row) for row in zip(*head.to_pydict().values(), strict=False))
    return ImportPreview(
        kind="parquet",
        source=request.path.name,
        columns=columns,
        rows=rows,
        row_count=int(parquet.metadata.num_rows),
        notes=(f"الصفوف: {int(parquet.metadata.num_rows):,}",),
    )


#: The text-layer column is read by a person, so it is spelled in Arabic: a raw
#: ``True``/``False`` in the grid is the program's type showing through.
PDF_TEXT_LAYER_PRESENT = "نعم"
PDF_TEXT_LAYER_MISSING = "لا"


def _text_layer_cell(present: bool) -> str:
    """The text-layer flag as the screen and the loaded table spell it."""
    return PDF_TEXT_LAYER_PRESENT if present else PDF_TEXT_LAYER_MISSING


def _pdf_table_rows(rows: list[list[Any]]) -> list[list[Any]]:
    """The page rows with the text-layer flag written as Arabic.

    One mapping for the preview and for the table the import creates: two
    spellings of the same column is how a screen and a report start to disagree.
    """
    return [[*row[:2], _text_layer_cell(bool(row[2]))] for row in rows]


def _pdf_rows(path: Path, limit: int | None) -> tuple[list[list[Any]], int]:
    """Pages of a PDF as (page number, text) through the Phase 4 extractor."""
    document = open_document(path)
    try:
        pages = len(document)
        rows: list[list[Any]] = []
        for number in range(pages if limit is None else min(pages, limit)):
            words = page_words(document[number], number)
            text = " ".join(str(getattr(word, "text", word)) for word in words)
            rows.append([number + 1, text, has_text_layer(words)])
        return rows, pages
    finally:
        closer = getattr(document, "close", None)
        if callable(closer):
            closer()


def _preview_pdf(request: ImportRequest, limit: int) -> ImportPreview:
    """Preview the first pages of a PDF and say how many pages it has."""
    rows, pages = _pdf_rows(request.path, limit)
    notes = ["طبقة نص: " + ("موجودة" if any(row[2] for row in rows) else "غير موجودة (يحتاج OCR)")]
    unread = ", ".join(str(row[0]) for row in rows if not row[2])
    if unread:
        notes.append(
            f"صفحات بلا طبقة نص كافية: {unread}. المعاينة لا تشغّل OCR للـPDF، "
            "فممكن أرقام ما تظهرش. راجع الأرقام في الملف الأصلي."
        )
    return ImportPreview(
        kind="pdf",
        source=request.path.name,
        columns=("الصفحة", "النص", "طبقة نص"),
        rows=tuple(tuple(row) for row in _pdf_table_rows(rows)),
        row_count=pages,
        notes=tuple(notes),
    )


def _document_rows(path: Path, limit: int | None) -> list[list[Any]]:
    """Paragraphs of a Word or PowerPoint file through the Phase 5 readers."""
    outline = read_docx(path) if path.suffix.lower() == ".docx" else read_pptx(path)
    paragraphs = list(outline.paragraphs)
    if limit is not None:
        paragraphs = paragraphs[:limit]
    return [[index + 1, str(getattr(item, "text", ""))] for index, item in enumerate(paragraphs)]


def _preview_document(request: ImportRequest, limit: int) -> ImportPreview:
    """Preview a Word or PowerPoint file as numbered paragraphs."""
    rows = _document_rows(request.path, limit)
    return ImportPreview(
        kind=detect_kind(request.path),
        source=request.path.name,
        columns=("الترتيب", "النص"),
        rows=tuple(tuple(row) for row in rows),
        row_count=len(rows),
        notes=("الفقرة بترتيبها في المستند",),
    )


def _json_rows(path: Path) -> tuple[tuple[str, ...], list[list[Any]]]:
    """Records of a JSON file, keeping the field order the file uses."""
    document = read_structured(path)
    records = list(document.json.records if document.json else [])
    columns: list[str] = []
    for record in records:
        for key in record:
            if str(key) not in columns:
                columns.append(str(key))
    rows = [[record.get(name) for name in columns] for record in records]
    return tuple(columns), rows


def _xml_rows(path: Path) -> tuple[tuple[str, ...], list[list[Any]], int, str | None]:
    """The repeated rows inside any XML document, plus how many elements it holds."""
    document = read_generic_xml(path)
    columns: list[str] = []
    for record in document.records:
        for key in record:
            if key not in columns:
                columns.append(key)
    rows = [[record.get(name, "") for name in columns] for record in document.records]
    return tuple(columns), rows, document.element_count, document.repeated_tag


def _preview_xml(request: ImportRequest, limit: int) -> ImportPreview:
    """Preview an XML document: its repeated rows, or a note saying it has none."""
    columns, rows, elements, repeated = _xml_rows(request.path)
    notes = [f"العناصر: {elements:,}"]
    if repeated is None:
        notes.append("لا يوجد عنصر متكرر يمكن تحويله إلى صفوف")
    else:
        notes.append(f"الصفوف من العنصر المتكرر: {repeated}")
    return ImportPreview(
        kind="xml",
        source=request.path.name,
        columns=columns,
        rows=tuple(tuple(row) for row in rows[:limit]),
        row_count=len(rows),
        notes=tuple(notes),
    )


def _preview_json(request: ImportRequest, limit: int) -> ImportPreview:
    """Preview a JSON file's records."""
    columns, rows = _json_rows(request.path)
    notes = ("ملف JSON: " + f"{len(rows):,} سجلًا",) if rows else ("الملف بلا سجلات",)
    return ImportPreview(
        kind="json",
        source=request.path.name,
        columns=columns,
        rows=tuple(tuple(row) for row in rows[:limit]),
        row_count=len(rows),
        notes=notes,
    )


def _mail_row(path: Path) -> list[Any]:
    """One message as a single row: who, when, subject, size, attachments."""
    message = read_msg(path) if path.suffix.lower() == ".msg" else read_eml(path)
    attachments = getattr(message, "attachments", ())
    return [
        str(getattr(message, "sender", "")),
        str(getattr(message, "subject", "")),
        str(getattr(message, "date", "")),
        len(str(getattr(message, "body_text", ""))),
        len(attachments),
    ]


def _preview_statement(request: ImportRequest, limit: int) -> ImportPreview:
    """كشف بنك كمعاينة: صفوف بعمودين للمدين والدائن، وأول صفوف منه."""
    fmt, rows = read_statement_table(request.path)
    return ImportPreview(
        kind="statement",
        source=request.path.name,
        columns=STATEMENT_COLUMNS,
        rows=tuple(rows[:limit]),
        row_count=len(rows),
        notes=(f"كشف بنك بصيغة {fmt}", "المدين والدائن عمودين منفصلين"),
    )


#: أعمدة جدول الكميات اللي بيتولد من الرسم.
DXF_COLUMNS: tuple[str, ...] = ("الطبقة", "النوع", "العدد")

#: كام بُعد يتكتب في سطر الملاحظات قبل ما يتقال «وكذا كمان».
DXF_DIMENSIONS_SHOWN = 6


def _dxf_rows(path: Path) -> tuple[list[list[Any]], int, Drawing]:
    """صفوف الكميات من الرسم: طبقة × نوع × عدد، وأول صفوف للمعاينة."""
    drawing = read_dxf(path)
    rows = [[layer, kind, count] for layer, kind, count in drawing.layer_types]
    return rows, len(rows), drawing


def _dxf_notes(drawing: Drawing) -> tuple[str, ...]:
    """اللي المستخدم لازم يعرفه مع الجدول: الوحدات، الإصدار، الأبعاد، والتحذيرات."""
    notes = [
        f"رسم DXF إصدار {drawing.version} · الوحدات: {drawing.units}",
        f"{drawing.entities} كيان على {len(drawing.layers)} طبقة",
    ]
    if drawing.dimensions:
        shown = " · ".join(
            dimension.text for dimension in drawing.dimensions[:DXF_DIMENSIONS_SHOWN]
        )
        rest = len(drawing.dimensions) - DXF_DIMENSIONS_SHOWN
        more = "" if rest <= 0 else f" و{rest} كمان"
        notes.append(f"{len(drawing.dimensions)} بُعد مقروء: {shown}{more}")
    if drawing.texts:
        notes.append(f"نصوص الرسم: {' · '.join(drawing.texts[:4])}")
    # تحذير البلوكات بيظهر مع النتيجة نفسها، مش في اللوج.
    notes.extend(drawing.warnings)
    return tuple(notes)


def _preview_dxf(request: ImportRequest, limit: int) -> ImportPreview:
    """معاينة رسم هندسي: جدول كميات، والوحدات والأبعاد في الملاحظات."""
    rows, total, drawing = _dxf_rows(request.path)
    return ImportPreview(
        kind="dxf",
        source=request.path.name,
        columns=DXF_COLUMNS,
        rows=tuple(tuple(row) for row in rows[:limit]),
        row_count=total,
        notes=_dxf_notes(drawing),
    )


#: أعمدة جدول القنوات اللي بيتعرض لملف القياس.
MEASUREMENT_COLUMNS: tuple[str, ...] = (
    "القناة",
    "الوحدة",
    "عدد النقاط",
    "من",
    "إلى",
    "أدنى",
    "أعلى",
    "المتوسط",
)


def _measurement_row(channel: Channel) -> tuple[Any, ...]:
    """صف قناة واحدة: الاسم والوحدة والعدد والمدى والمتوسط."""
    first = channel.first
    last = channel.last
    return (
        channel.name,
        # الوحدة اللي في الملف. لو مش موجودة بتفضل فاضية — مفيش وحدة مخترعة.
        channel.unit,
        channel.points,
        first.isoformat(sep=" ") if first else "",
        last.isoformat(sep=" ") if last else "",
        str(channel.minimum) if channel.minimum is not None else "",
        str(channel.maximum) if channel.maximum is not None else "",
        str(channel.average) if channel.average is not None else "",
    )


def _interval_text(seconds: float) -> str:
    """الفاصل بصيغته: 5 ثوانٍ، ثانيتان، و0.5 ثانية زي ما هي.

    ``count_of`` بياخد عدد صحيح، والفاصل ممكن يكون كسر (0.5 ثانية) وده سليم:
    الكسر مش جمع مكسور، فبيفضل على شكله.
    """
    if float(seconds).is_integer():
        return count_of(int(seconds), "imports.measurement.seconds", latin=True)
    return f"{seconds:g} ثانية"


def _measurement_notes(measurement: Measurement) -> tuple[str, ...]:
    """اللي المستخدم لازم يعرفه: الفترة، والفاصل، وتحذيرات الملف نفسه."""
    notes = [
        f"{count_of(measurement.points, 'imports.measurement.readings', latin=True)} على "
        f"{count_of(len(measurement.channels), 'imports.measurement.channels', latin=True)}",
        f"فاصل القراءات: {_interval_text(measurement.interval_seconds)}"
        if measurement.interval_seconds
        else "قراءة واحدة، مفيش فاصل يتقاس",
        f"ترميز الملف: {measurement.encoding} · الفاصل: {measurement.delimiter!r}",
    ]
    notes.extend(measurement.warnings)
    return tuple(notes)


def preview_measurement(request: ImportRequest) -> ImportPreview:
    """معاينة ملف قياس: صف لكل قناة.

    بتتنادى صراحةً من الشاشة لما المستخدم يقول «ده ملف قياس»، **مش بكشف تلقائي**:
    ملف CSV عادي مساره زي ما هو، وقراءة القياس ما بتغيّرش سلوكه.
    """
    measurement = read_measurement_csv(request.path, encoding=request.encoding)
    rows = tuple(_measurement_row(channel) for channel in measurement.channels)
    return ImportPreview(
        kind="measurement",
        source=request.path.name,
        columns=MEASUREMENT_COLUMNS,
        rows=rows,
        row_count=len(rows),
        delimiter=measurement.delimiter,
        notes=_measurement_notes(measurement),
    )


def measurement_series(request: ImportRequest) -> tuple[tuple[dict[str, Any], ...], ...]:
    """سلسلة كل قناة بالشكل اللي `omni.engineering.series.clean` بياخده بالحرف."""
    measurement = read_measurement_csv(request.path, encoding=request.encoding)
    return tuple(channel.rows() for channel in measurement.channels)


def _preview_mail(request: ImportRequest, _limit: int) -> ImportPreview:
    """Preview one mail file as a single row."""
    row = _mail_row(request.path)
    return ImportPreview(
        kind=detect_kind(request.path),
        source=request.path.name,
        columns=("المرسل", "الموضوع", "التاريخ", "طول النص", "المرفقات"),
        rows=(tuple(row),),
        row_count=1,
        notes=("رسالة واحدة = صف واحد",),
    )


def _sqlite_parts(request: ImportRequest) -> tuple[str, tuple[str, ...], list[list[Any]], int]:
    """Tables of a SQLite file, and the columns and rows of the chosen one."""
    connector = SqliteConnector(request.path)
    try:
        raw = connector.connection
        names = [
            str(row[0])
            for row in raw.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' "
                "AND name NOT LIKE 'sqlite_%' ORDER BY name"
            ).fetchall()
        ]
        if not names:
            raise OmniValueError(
                "الملف بلا صفوف: لا يوجد جدول في قاعدة البيانات",
                code="OMNI-IO-006",
                context={"path": str(request.path)},
            )
        chosen = request.sheet if request.sheet in names else names[0]
        columns = tuple(str(row[1]) for row in raw.execute(f"PRAGMA table_info({_ident(chosen)})"))
        rows = [
            list(row)
            for row in raw.execute(
                f"SELECT * FROM {_ident(chosen)} LIMIT {PREVIEW_ROWS}"  # noqa: S608
            ).fetchall()
        ]
        total = int(raw.execute(f"SELECT COUNT(*) FROM {_ident(chosen)}").fetchone()[0])  # noqa: S608
        return chosen, columns, rows, total
    finally:
        connector.close()


def _preview_sqlite(request: ImportRequest, limit: int) -> ImportPreview:
    """Preview one table of a SQLite database, read-only."""
    chosen, columns, rows, total = _sqlite_parts(request)
    return ImportPreview(
        kind="sqlite",
        source=request.path.name,
        columns=columns,
        rows=tuple(tuple(row) for row in rows[:limit]),
        row_count=total,
        sheet=chosen,
        notes=(f"الجدول: {chosen} • قراءة فقط",),
    )


#: One Arabic sentence per kind, for a file the reader could not open.
FAILURE_HINTS: dict[str, str] = {
    "pdf": "تعذّر قراءة ملف PDF: قد يكون محمياً بكلمة مرور أو تالفاً",
    "xlsx": "تعذّر قراءة المصنف: قد يكون تالفاً أو محمياً بكلمة مرور",
    "xls": "تعذّر قراءة المصنف: قد يكون تالفاً أو محمياً بكلمة مرور",
    "xlsb": "تعذّر قراءة المصنف: قد يكون تالفاً أو محمياً بكلمة مرور",
    "ods": "تعذّر قراءة المصنف: قد يكون تالفاً أو محمياً بكلمة مرور",
    "csv": "تعذّر قراءة الملف النصي: الترميز غير قابل للفك أو الفاصل غير واضح",
    "tsv": "تعذّر قراءة الملف النصي: الترميز غير قابل للفك أو الفاصل غير واضح",
    "json": "تعذّر قراءة الملف المنظم: بنية JSON غير صحيحة",
    "xml": "تعذّر قراءة الملف المنظم: بنية XML غير صحيحة",
    "sqlite": "تعذّر فتح قاعدة البيانات: الملف مقفل أو ليس قاعدة SQLite",
    "parquet": "تعذّر قراءة ملف Parquet: الملف تالف أو غير مكتمل",
    "docx": "تعذّر قراءة مستند Word: الملف تالف أو محمي",
    "pptx": "تعذّر قراءة عرض PowerPoint: الملف تالف أو محمي",
    "eml": "تعذّر قراءة الرسالة: الملف تالف أو غير مكتمل",
    "msg": "تعذّر قراءة الرسالة: الملف تالف أو غير مكتمل",
}

ARABIC_LETTERS = set("ابتثجحخدذرزسشصضطظعغفقكلمنهويىةءأإآؤئ")


def _already_arabic(error: Exception) -> bool:
    """Whether the message is already a sentence written for the user."""
    text = str(error)
    return bool(ARABIC_LETTERS & set(text))


#: The code a licence refusal carries. A refused feature is not a broken file:
#: the user must read which feature is not in their edition, not that the file
#: failed, or they will believe the program is broken while it is working.
LICENCE_CODE = "OMNI-LICENCE-002"


def refusal(error: Exception) -> OmniError | None:
    """The licence refusal inside ``error``, with its own sentence and code."""
    code = getattr(error, "code", "")
    if code == LICENCE_CODE:
        message = getattr(error, "message", "") or str(error)
        return OmniValueError(
            message, code=LICENCE_CODE, context=dict(getattr(error, "context", {}))
        )
    text = str(error)
    if LICENCE_CODE in text:
        message = text.split(LICENCE_CODE, 1)[1].lstrip("] ").strip()
        return OmniValueError(message or text, code=LICENCE_CODE, context={"reason": "licence"})
    return None


def explain_failure(kind: str, error: Exception) -> OmniValueError:
    """Turn a reader's exception into a sentence the user can act on.

    The reader's own words are kept after the sentence, because they are what
    says which of the possibilities happened; a message that only says "failed"
    leaves the user with nothing to try.
    """
    base = FAILURE_HINTS.get(kind, "تعذّر قراءة الملف")
    detail = str(error).strip()
    context = {"kind": kind, "reason": type(error).__name__}
    # A file another program holds is not an encoding problem, and telling the
    # reader it is sends them to look at the wrong thing. Windows reports this as
    # `[WinError 32] The process cannot access the file because it is being used
    # by another process`, and that used to arrive as «الترميز غير قابل للفك».
    if isinstance(error, PermissionError) or getattr(error, "winerror", None) in (5, 32):
        return OmniValueError(
            "تعذّر قراءة الملف: الملف مفتوح في برنامج تاني أو مقفول. اقفل البرنامج "
            "اللي فاتحه (إكسل مثلًا) وجرّب تاني.",
            code="OMNI-IO-016",
            context={**context, "reason": "busy"},
        )
    if not detail:
        return OmniValueError(base, code="OMNI-IO-010", context=context)
    return OmniValueError(f"{base} — التفصيل: {detail[:300]}", code="OMNI-IO-010", context=context)


def _coded(error: Exception, kind: str) -> OmniValueError:
    """An error that already speaks Arabic still needs a code for the screen to act on.

    A refusal written in Arabic used to be re-raised as it arrived, so the screen
    got a plain ``ValueError`` with a sentence and no code - nothing to branch on,
    nothing to look up. The sentence is kept exactly as it is; only the type and
    the code are added.
    """
    if isinstance(error, OmniValueError):
        return error
    return OmniValueError(
        str(error),
        code="OMNI-IMP-010",
        context={"kind": kind, "reason": type(error).__name__},
    )


def _guarded(kind: str, call: Callable[[], ImportPreview]) -> ImportPreview:
    """Run a reader, and report a failure as an Arabic sentence, not a traceback."""
    try:
        return call()
    except Exception as error:  # a reader's own exception type is not a user message
        blocked = refusal(error)
        if blocked is not None:
            raise blocked from error
        if isinstance(error, ValueError) and _already_arabic(error):
            raise _coded(error, kind) from error
        raise explain_failure(kind, error) from error


def preview(request: ImportRequest, limit: int = PREVIEW_ROWS) -> ImportPreview:
    """Read the first rows and the row count, in a child process.

    The child is the point: a file built to crash or exhaust a parser must not be
    able to end the application, and no thread can promise that. What crosses the
    boundary is the request and the finished preview.
    """
    kind = detect_kind(request.path)
    if kind.startswith(plugin_extensions.PLUGIN_KIND_PREFIX):
        # A format plugin already runs in a sandboxed child of its own
        # (omni.plugins.sandbox), and the registry that knows which plugin claims
        # the suffix lives in this process. The isolated reader child is a fresh
        # interpreter wherever there is no fork, so on Windows it found no
        # registry and refused the file as an unknown format. The plugin's own
        # boundary is the isolation here; nothing of the plugin runs in this one.
        return _with_quality(_preview_plugin(request, kind, limit))
    try:
        result = isolate.run("preview", (request, limit))
    except isolate.IsolationError as error:
        blocked = refusal(error)
        if blocked is not None:
            raise blocked from error
        raise explain_failure(kind, error) from error
    return _with_quality(result)


OCR_IMAGE_NOTE: Final[str] = "من OCR — يحتاج تحقق"
OCR_IMAGE_NUMBERS_NOTE: Final[str] = (
    "ممكن OCR يقرأ أرقام غلط أو يفوّت أرقام خالص. راجع كل الأرقام في الصورة الأصلية."
)


def _image_lines(path: Path, limit: int | None = None) -> list[list[Any]]:
    """Read an image through the OCR engine, one row per recognised line.

    A screenshot or a photographed invoice reaches the same recogniser the scanned
    PDFs use. Every row is marked as OCR text: nothing read off a picture is
    presented as confirmed, the same rule the extracted amounts follow.
    """
    from omni.extract.ocr import OcrError, available_languages, ocr_image  # noqa: PLC0415  # the OCR stack is optional; imported only when an image is read

    if not available_languages():
        raise OmniValueError(
            "OCR غير متاح على الجهاز: لا توجد لغة Tesseract مثبّتة لقراءة الصور",
            code="OMNI-IO-012",
            context={"path": str(path)},
        )
    try:
        words, _meta = ocr_image(path.read_bytes(), page=0, dpi=300)
    except OcrError as error:
        raise OmniValueError(
            f"تعذّر تشغيل OCR على الصورة: {error}",
            code="OMNI-IO-013",
            context={"path": str(path), "reason": type(error).__name__},
        ) from error

    lines: dict[int, list[tuple[float, str]]] = {}
    for word in words:
        text = getattr(word, "text", "") or ""
        if not text.strip():
            continue
        box = getattr(word, "bbox", None)
        top = float(getattr(box, "y0", 0.0) or 0.0)
        key = int(top // 12)
        lines.setdefault(key, []).append((float(getattr(box, "x0", 0.0) or 0.0), text))
    rows: list[list[Any]] = []
    for index, key in enumerate(sorted(lines)):
        text = " ".join(piece for _x, piece in sorted(lines[key]))
        rows.append([index + 1, text, OCR_IMAGE_NOTE])
    if limit is not None:
        rows = rows[:limit]
    return rows


def _preview_image(request: ImportRequest, limit: int) -> ImportPreview:
    """Preview an image as the lines the recogniser read out of it."""
    rows = _image_lines(request.path, limit)
    return ImportPreview(
        kind="image",
        source=request.path.name,
        columns=("السطر", "النص", OCR_IMAGE_NOTE),
        rows=tuple(tuple(row) for row in rows),
        row_count=len(rows),
        notes=(OCR_IMAGE_NOTE, OCR_IMAGE_NUMBERS_NOTE),
    )


def _execute_image(request: ImportRequest, connection: duckdb.DuckDBPyConnection) -> int:
    """Load an image's recognised lines as a table."""
    rows = _image_lines(request.path)
    table = _table_from_rows(("السطر", "النص", OCR_IMAGE_NOTE), list(rows))
    if table.num_rows == 0:
        raise OmniValueError(
            "الصورة مافيهاش نص مقروء",
            code="OMNI-IO-014",
            context={"path": str(request.path)},
        )
    connection.register(request.table_name, table)
    return int(table.num_rows)


def _execute_statement(request: ImportRequest, connection: duckdb.DuckDBPyConnection) -> int:
    """حمّل كشف البنك كجدول في المشروع، بنفس عقد باقي الاستيراد."""
    _fmt, rows = read_statement_table(request.path)
    if not rows:
        raise OmniValueError(
            "الكشف مافيهوش حركات، لا شيء لاستيراده",
            code="OMNI-IO-007",
            context={"path": str(request.path), "rows": 0},
        )
    table = _table_from_rows(STATEMENT_COLUMNS, [list(row) for row in rows])
    connection.register(request.table_name, table)
    return int(table.num_rows)


def _row_is_blank(row: Sequence[Any]) -> bool:
    """True when every cell in a row is empty or whitespace."""
    return all(cell is None or not str(cell).strip() for cell in row)


def _refuse_blank_data_rows(rows: Sequence[Sequence[Any]], path: Path) -> None:
    """Refuse a file that holds rows but no data in any of them.

    A statement exported with trailing blank lines still reports a row count, so a
    count of zero never fires and the user is handed an empty table with no reason.
    One sentence naming the cause is the answer, not a silently empty grid.

    This runs in the parent, on the preview the child returned: a refusal is a
    result the screen can print, never something the child has to survive.
    """
    if not rows:
        return
    if any(not _row_is_blank(row) for row in rows):
        return
    raise OmniValueError(
        "الملف مافيهوش صفوف بيانات — كل السطور فاضية",
        code="OMNI-IO-011",
        context={"path": str(path), "rows": len(rows)},
    )


def _with_quality(result: ImportPreview) -> ImportPreview:
    """Put every preview through normalization and validation before it is shown.

    Reading a file is not the same as understanding it. A cell carrying diacritics
    or Arabic-Indic digits is normalized here, and a column with a hole in it is
    reported here, so the file that reaches the grid has already been checked and
    the reader is told what changed.
    """
    if not result.rows:
        return result
    # Before the column check: a file of blank lines has rows but no columns, and
    # that is exactly the file that used to reach the screen as an empty grid.
    _refuse_blank_data_rows(result.rows, Path(result.source))
    if not result.columns:
        return result
    quality = check_rows(result.columns, result.rows)
    # The rows keep the text the file actually holds: the normalization key is for
    # matching, and writing «احمد» over «أحمد» would change the user's data to make
    # a check pass. What changes is the note that says the gate ran.
    return replace(result, notes=(*result.notes, *quality.notes_ar()))


def _preview_inline(request: ImportRequest, limit: int = PREVIEW_ROWS) -> ImportPreview:
    """Read the first rows and the row count without loading everything."""
    kind = detect_kind(request.path)
    if kind.startswith(plugin_extensions.PLUGIN_KIND_PREFIX):
        return _preview_plugin(request, kind, limit)
    readers = {
        **dict.fromkeys(TEXT_KINDS, _preview_text),
        **dict.fromkeys(WORKBOOK_KINDS, _preview_workbook),
        **dict.fromkeys({"docx", "pptx"}, _preview_document),
        **dict.fromkeys(MAIL_KINDS, _preview_mail),
        **dict.fromkeys(STATEMENT_KINDS, _preview_statement),
        "parquet": _preview_parquet,
        "pdf": _preview_pdf,
        "json": _preview_json,
        "xml": _preview_xml,
        "sqlite": _preview_sqlite,
        **dict.fromkeys(IMAGE_KINDS, _preview_image),
        **dict.fromkeys(DXF_KINDS, _preview_dxf),
    }
    return _guarded(kind, lambda: readers[kind](request, limit))


def _preview_plugin(request: ImportRequest, kind: str, limit: int) -> ImportPreview:
    """Preview a file a format plugin reads, in the shape the import screen draws."""
    plugin_id = _plugin_id(kind)
    answer = plugin_extensions.call_format(plugin_id, request.path, limit)
    notes = (*answer.notes, f"إضافة: {plugin_id}")
    if not answer.rows:
        notes = (*notes, "الملف بلا صفوف")
    return ImportPreview(
        kind=kind,
        source=request.path.name,
        columns=answer.columns,
        rows=answer.rows[:limit],
        row_count=answer.row_count,
        delimiter=None,
        sheet=None,
        notes=notes,
    )


def _execute_plugin(
    request: ImportRequest, connection: duckdb.DuckDBPyConnection, kind: str
) -> int:
    """Load a plugin-read file as a table, from the rows the plugin returned."""
    answer = plugin_extensions.call_format(_plugin_id(kind), request.path, None)
    table = _table_from_rows(answer.columns, [list(row) for row in answer.rows])
    if table.num_rows == 0:
        raise OmniValueError(
            "الملف بلا صفوف، لا شيء لاستيراده",
            code="OMNI-IO-007",
            context={"path": str(request.path), "rows": 0},
        )
    connection.register(request.table_name, table)
    return int(table.num_rows)


def plan(request: ImportRequest) -> list[str]:
    """The steps the import will take, in the order the user will see them."""
    kind = detect_kind(request.path)
    steps = [f"قراءة الملف: {request.path.name} ({kind})"]
    if kind in WORKBOOK_KINDS:
        steps.append(f"الورقة: {request.sheet or 'الأولى'}")
    if kind in TEXT_KINDS:
        guess = resolved_encoding(request)
        steps.append(f"{_encoding_note(guess)} • الفاصل: {request.delimiter or 'يُكتشف'}")
    if kind in TEXT_KINDS:
        steps.append("تدفق الصفوف إلى جدول بدون تحميل الملف كله")
    steps.append(f"إنشاء الجدول: {request.table_name}")
    steps.append("فحص الأنواع والتكرار قبل العرض")
    return steps


def _table_from_rows(columns: tuple[str, ...], rows: list[list[Any]]) -> pa.Table:
    """Build an Arrow table from plain rows, widening the types it sees."""
    if not columns:
        raise OmniValueError(
            "الملف بلا صفوف، لا شيء لاستيراده",
            code="OMNI-IO-007",
            context={"columns": 0},
        )
    columns_data: list[pa.Array] = []
    for index in range(len(columns)):
        values = [row[index] if index < len(row) else None for row in rows]
        columns_data.append(pa.array(values))
    return pa.Table.from_arrays(columns_data, names=list(columns))


def _stream_text_into(request: ImportRequest, connection: duckdb.DuckDBPyConnection) -> int:
    """Stream a delimited file into the connection one batch at a time."""
    total = 0
    encoding = resolved_encoding(request).encoding
    # `ignore_cleanup_errors` matters on Windows: a TemporaryDirectory that still
    # has an open handle cannot be deleted, and the failure used to surface as
    # "تعذّر قراءة الملف النصي: الترميز غير قابل للفك" - an encoding sentence for
    # a file-lock error, which sends the reader to the wrong place entirely. The
    # reader below is closed before the folder goes, so this is the second line
    # of defence, not the first.
    with tempfile.TemporaryDirectory(prefix="omni-import-", ignore_cleanup_errors=True) as folder:
        target = Path(folder) / "stream.arrow"
        stream_text_to_arrow(
            request.path,
            target,
            budget=MemoryBudget(spill_dir=Path(folder)),
            encoding=encoding,
            delimiter=request.delimiter or sniff_delimiter(request.path, encoding),
        )
        reader = pa.ipc.open_stream(target)
        try:
            for index, batch in enumerate(reader):
                table = pa.Table.from_batches([batch])
                if table.num_rows == 0:
                    continue
                connection.register("_omni_batch", table)
                if index == 0:
                    connection.execute(
                        f"CREATE TABLE {_ident(request.table_name)} AS SELECT * FROM _omni_batch"  # noqa: S608
                    )
                else:
                    connection.execute(
                        f"INSERT INTO {_ident(request.table_name)} SELECT * FROM _omni_batch"  # noqa: S608
                    )
                total += int(table.num_rows)
        finally:
            # Close the Arrow file before the folder is removed: Windows refuses
            # to delete a directory that still holds an open file.
            reader.close()
            connection.unregister("_omni_batch")
    return total


def _duckdb_text_into(request: ImportRequest, connection: duckdb.DuckDBPyConnection) -> int:
    """Let DuckDB stream the text file itself: bounded memory, one pass."""
    delimiter = request.delimiter or sniff_delimiter(
        request.path, resolved_encoding(request).encoding
    )
    # The file is read as text and typed here, because DuckDB's own guess leaves
    # an exported column of «1,250.00» and «(900.00)» as text: a thousands
    # separator or an accounting negative is what Excel writes, and a text
    # amount means no total, no correlation and a scan that cannot run.
    connection.execute(
        f"CREATE TABLE {_ident(request.table_name)} AS SELECT * FROM read_csv_auto("  # noqa: S608
        "?, delim=?, header=true, all_varchar=true, sample_size=-1)",
        [str(request.path), delimiter],
    )
    _cast_accounting_numbers(connection, request.table_name)
    counted = connection.execute(f"SELECT count(*) FROM {_ident(request.table_name)}")  # noqa: S608
    first = counted.fetchone()
    return int(first[0]) if first else 0


def _cleaned(name: str) -> str:
    """One text value with the accounting decorations removed, still text."""
    # One cleaning rule for the whole program: the in-memory path and the Parquet
    # path used to carry two copies, and only one of them was kept right.
    return columnar._unformatted(name)


def _numeric_text(name: str, kind: str = "DOUBLE") -> str:
    """One text column read as a number: thousands separators, (900) as minus."""
    return f"try_cast({_cleaned(name)} AS {kind})"


def _decimals(name: str) -> str:
    """The decimal places a cleaned text value carries, as a number."""
    cleaned = _cleaned(name)
    return (
        f"CASE WHEN position('.' IN {cleaned}) > 0 "
        f"THEN length({cleaned}) - position('.' IN {cleaned}) ELSE 0 END"
    )


def _money_types(
    connection: duckdb.DuckDBPyConnection, table: str, money: dict[str, int]
) -> dict[str, str]:
    """The exact type for each numeric text column, or DOUBLE when it cannot be exact.

    A scale taken from the data can still overflow DECIMAL's 38 digits, and a cast
    that fails leaves the column a float rather than lose a value.
    """
    guards = []
    for index, (name, decimals) in enumerate(money.items()):
        kind = "BIGINT" if decimals == 0 else f"DECIMAL(38,{decimals})"
        guards.append(
            f"count(*) FILTER (WHERE {_ident(name)} IS NOT NULL AND "
            f"try_cast({_cleaned(name)} AS {kind}) IS NULL) AS g{index}"
        )
    checked = (
        connection.execute(
            f"SELECT {', '.join(guards)} FROM {_ident(table)}"  # noqa: S608
        ).fetchone()
        or ()
    )
    chosen: dict[str, str] = {}
    for index, (name, decimals) in enumerate(money.items()):
        if checked[index]:
            chosen[name] = "DOUBLE"
        else:
            chosen[name] = "BIGINT" if decimals == 0 else f"DECIMAL(38,{decimals})"
    return chosen


def _cast_accounting_numbers(  # noqa: PLR0912 - one branch per shape it finds
    connection: duckdb.DuckDBPyConnection, table: str
) -> dict[str, str]:
    """Give every text column that holds only numbers, dates or times its type.

    One scan answers all three questions per column, and a column is only cast
    when *every* value it holds converts: one stray note in a column of amounts
    leaves the column text, because guessing there would silently turn a real
    value into nothing. The rebuild keeps the columns in the order the file had
    them, so nothing moves under the reader.
    """
    described = connection.execute(f"DESCRIBE {_ident(table)}").fetchall()
    columns = [(str(row[0]), str(row[1])) for row in described]
    texts = [name for name, kind in columns if kind.upper() == "VARCHAR"]
    if not texts:
        return {}
    checks: list[str] = []
    for index, name in enumerate(texts):
        column = _ident(name)
        checks.extend(
            (
                f"count(*) FILTER (WHERE {column} IS NOT NULL AND "
                f"{_numeric_text(name)} IS NULL) AS n{index}",
                f"count(*) FILTER (WHERE {column} IS NOT NULL AND "
                f"try_cast(trim({column}) AS DATE) IS NULL) AS d{index}",
                f"count(*) FILTER (WHERE {column} IS NOT NULL AND "
                f"try_cast(trim({column}) AS TIMESTAMP) IS NULL) AS t{index}",
                f"count({column}) AS c{index}",
                f"max({_decimals(name)}) AS s{index}",
            )
        )
    # Every identifier is quoted by _ident; the expressions are built here.
    row = connection.execute(f"SELECT {', '.join(checks)} FROM {_ident(table)}").fetchone()  # noqa: S608
    if row is None:
        return {}
    chosen: dict[str, str] = {}
    money: dict[str, int] = {}
    for index, name in enumerate(texts):
        failed_number, failed_date, failed_time, filled, scale = row[index * 5 : index * 5 + 5]
        if not filled:
            continue
        if not failed_number:
            decimals = int(scale or 0)
            if decimals == 0:
                money[name] = 0
            elif decimals <= MAX_MONEY_SCALE:
                money[name] = decimals
            else:
                chosen[name] = "DOUBLE"
        elif not failed_date:
            chosen[name] = "DATE"
        elif not failed_time:
            chosen[name] = "TIMESTAMP"
    if money:
        chosen.update(_money_types(connection, table, money))
    if not chosen:
        return {}
    select: list[str] = []
    for name, _kind in columns:
        column = _ident(name)
        if name not in chosen:
            select.append(f"{column} AS {column}")
        elif chosen[name] == "DOUBLE":
            select.append(f"{_numeric_text(name)} AS {column}")
        elif chosen[name].startswith(("DECIMAL", "BIGINT")):
            select.append(f"{_numeric_text(name, chosen[name])} AS {column}")
        else:
            select.append(f"try_cast(trim({column}) AS {chosen[name]}) AS {column}")
    staging = f"{table}__typed"
    # Every identifier is quoted by _ident; the casts are chosen above.
    connection.execute(
        f"CREATE TABLE {_ident(staging)} AS SELECT {', '.join(select)} "  # noqa: S608
        f"FROM {_ident(table)}"
    )
    connection.execute(f"DROP TABLE {_ident(table)}")
    connection.execute(f"ALTER TABLE {_ident(staging)} RENAME TO {_ident(table)}")
    return chosen


def _columnar_text_into(
    request: ImportRequest, connection: duckdb.DuckDBPyConnection, storage: Path
) -> int:
    """Stream a delimited file into Parquet on disk and expose it as a view.

    Nothing is materialised in the connection: the table the rest of the app
    queries is a view over the file, so opening a ten-million-row file costs one
    streaming pass and a footer read, not a heap-sized table.
    """
    storage = Path(storage)
    target = storage / f"{request.table_name}.parquet"
    encoding = resolved_encoding(request).encoding
    delimiter = request.delimiter or sniff_delimiter(request.path, encoding)
    written = columnar.write_parquet(
        connection,
        source=request.path,
        target=target,
        delimiter=delimiter,
        encoding=encoding,
    )
    if written.rows == 0:
        raise OmniValueError(
            "الملف بلا صفوف، لا شيء لاستيراده",
            code="OMNI-IO-007",
            context={"path": str(request.path), "rows": 0},
        )
    # The same rule as the in-memory import: a column of «1,250.00» and
    # «(900.00)» is a number, and it is typed here too, because this is the path
    # the window itself takes when a file is opened.
    columnar.retype_parquet(connection, written.path)
    columnar.register_view(connection, request.table_name, written.path)
    return int(written.rows)


def _peek_data_rows(path: Path, limit: int = 500) -> list[list[Any]]:
    """The first data rows of a delimited file, header excluded, for a blank check."""
    try:
        with path.open("r", encoding="utf-8", errors="replace", newline="") as handle:
            rows: list[list[Any]] = []
            for index, row in enumerate(iter_text_rows(handle)):
                if index == 0:
                    continue  # the header names the columns; it is not data
                rows.append(list(row))
                if len(rows) >= limit:
                    break
            return rows
    except (OSError, UnicodeError):
        return []


def _execute_text(
    request: ImportRequest,
    connection: duckdb.DuckDBPyConnection,
    *,
    stream: bool,
    storage: Path | None = None,
) -> int:
    """Load a delimited file, streaming either way, and count what landed."""
    if storage is not None:
        return _columnar_text_into(request, connection, storage)
    if stream:
        try:
            rows = _stream_text_into(request, connection)
        except StreamError as exc:
            raise OmniValueError(
                "الملف بلا صفوف، لا شيء لاستيراده",
                code="OMNI-IO-007",
                context={"path": str(request.path)},
            ) from exc  # one long line keeps the assert and its message together
    else:
        rows = _duckdb_text_into(request, connection)
    # Before the count: a file of blank lines writes zero rows, so the count fires
    # first and the user is told "no rows" when the truth is "rows, none of them data".
    _refuse_blank_data_rows(_peek_data_rows(request.path), request.path)
    if rows == 0:
        raise OmniValueError(
            "الملف بلا صفوف، لا شيء لاستيراده",
            code="OMNI-IO-007",
            context={"path": str(request.path), "rows": 0},
        )
    return rows


def workbook_table(request: ImportRequest) -> Any:
    """Read a workbook into one Arrow table, without touching a connection.

    Reading is the slow half of opening a large workbook and it needs nothing
    but the file, so it is kept apart from registering the table: the screen can
    run this on a worker thread and stay answerable while it happens.
    """
    result = ingest(request.path, options=IngestOptions())
    if not result.tables:
        # No sheet at all means the engine could not read the file: a workbook
        # with an empty sheet still comes back with one table.
        raise OmniValueError(
            FAILURE_HINTS["xlsx"],
            code="OMNI-IO-008",
            context={"path": str(request.path)},
        )
    wanted = (request.sheet or "").strip()
    if wanted:
        # The preview reads the sheet the reader picked; the import used to take
        # the first table in the file, so a workbook opened on «Purchases» showed
        # purchases and loaded sales, and nothing said so.
        for table in result.tables:
            if table.sheet == wanted:
                return table.table
        raise OmniValueError(
            f"الورقة «{wanted}» مش موجودة في الملف. الأوراق اللي فيه: "
            + "، ".join(sorted({table.sheet for table in result.tables})),
            code="OMNI-IO-017",
            context={
                "path": str(request.path),
                "sheet": wanted,
                "sheets": sorted({table.sheet for table in result.tables}),
            },
        )
    return result.tables[0].table


def _execute_workbook(request: ImportRequest, connection: duckdb.DuckDBPyConnection) -> int:
    """Load the first table the Phase 3 engine found in a workbook."""
    table = workbook_table(request)
    connection.register(request.table_name, table)
    return int(table.num_rows)


def _execute_parquet(
    request: ImportRequest,
    connection: duckdb.DuckDBPyConnection,
    *,
    storage: Path | None = None,
) -> int:
    """Load a parquet file as it stands; it is already columnar.

    With ``storage`` the file is left where it is and exposed as a view: reading
    a ten-million-row Parquet file into Arrow costs more memory than the table
    itself, and a view lets DuckDB read only the columns and row groups a query
    needs. Without it the file is materialised, which is the old behaviour and
    stays the default for callers that edit the result.
    """
    if storage is not None:
        columnar.register_view(connection, request.table_name, request.path)
        return columnar.parquet_rows(request.path)
    table = pq.read_table(request.path)
    connection.register(request.table_name, table)
    return int(table.num_rows)


def _execute_rows(request: ImportRequest, connection: duckdb.DuckDBPyConnection, kind: str) -> int:
    """Load a document, record set, message or SQLite table built from rows."""
    if kind in STATEMENT_KINDS:
        return _execute_statement(request, connection)
    if kind == "pdf":
        rows, _pages = _pdf_rows(request.path, None)
        table = _table_from_rows(("الصفحة", "النص", "طبقة نص"), _pdf_table_rows(rows))
    elif kind in {"docx", "pptx"}:
        table = _table_from_rows(("الترتيب", "النص"), _document_rows(request.path, None))
    elif kind == "xml":
        columns, records, _elements, _tag = _xml_rows(request.path)
        table = _table_from_rows(columns, records)
    elif kind == "json":
        columns, records = _json_rows(request.path)
        table = _table_from_rows(columns, records)
    elif kind in DXF_KINDS:
        rows, _total, _drawing = _dxf_rows(request.path)
        table = _table_from_rows(DXF_COLUMNS, rows)
    elif kind in MAIL_KINDS:
        table = _table_from_rows(
            ("المرسل", "الموضوع", "التاريخ", "طول النص", "المرفقات"), [_mail_row(request.path)]
        )
    else:
        chosen, columns, _rows, _total = _sqlite_parts(request)
        raw = [list(row) for row in _sqlite_all_rows(request.path, chosen)]
        table = _table_from_rows(columns, raw)
    if table.num_rows == 0:
        raise OmniValueError(
            "الملف بلا صفوف، لا شيء لاستيراده",
            code="OMNI-IO-007",
            context={"path": str(request.path), "rows": 0},
        )
    connection.register(request.table_name, table)
    return int(table.num_rows)


def execute(
    request: ImportRequest,
    connection: duckdb.DuckDBPyConnection,
    *,
    stream: bool = False,
    storage: Path | None = None,
) -> int:
    """Register the file as a table on a connection and return its row count.

    Delimited text goes through DuckDB's own streaming reader by default, which
    keeps memory bounded and reads the file in one pass. ``stream=True`` uses
    the Phase 3 ``omni.ingest.streaming`` engine instead: slower, but it is the
    instrumented path that reports what it did.

    ``storage`` names a folder the table may live in: delimited text is written
    there once as typed Parquet and exposed as a view, and a Parquet file is
    exposed from where it already is. The table name, the columns, the values
    and the row order are the same either way; what changes is that the data
    stays on disk instead of in the process heap.
    """
    if not request.table_name.strip():
        raise OmniValueError(
            "اسم الجدول مطلوب",
            code="OMNI-IO-009",
            context={"path": str(request.path)},
        )
    kind = detect_kind(request.path)
    try:
        return _dispatch_execute(request, connection, kind, stream=stream, storage=storage)
    except ValueError as error:
        if _already_arabic(error):
            raise _coded(error, kind) from error
        raise explain_failure(kind, error) from error
    except Exception as error:  # a reader's own exception type is not a user message
        raise explain_failure(kind, error) from error


def _dispatch_execute(
    request: ImportRequest,
    connection: duckdb.DuckDBPyConnection,
    kind: str,
    *,
    stream: bool,
    storage: Path | None,
) -> int:
    """Send the request to the engine that owns this kind of file."""
    if kind.startswith(plugin_extensions.PLUGIN_KIND_PREFIX):
        return _execute_plugin(request, connection, kind)
    if kind in TEXT_KINDS:
        return _execute_text(request, connection, stream=stream, storage=storage)
    if kind in WORKBOOK_KINDS:
        return _execute_workbook(request, connection)
    if kind == "parquet":
        return _execute_parquet(request, connection, storage=storage)
    if kind in IMAGE_KINDS:
        return _execute_image(request, connection)
    return _execute_rows(request, connection, kind)


def _sqlite_all_rows(path: Path, table: str) -> Iterator[list[Any]]:
    """Every row of one SQLite table, read-only, one fetch at a time."""
    connector = SqliteConnector(path)
    try:
        cursor = connector.connection.execute(f"SELECT * FROM {_ident(table)}")  # noqa: S608
        while True:
            batch = cursor.fetchmany(BATCH_ROWS)
            if not batch:
                break
            for row in batch:
                yield list(row)
    finally:
        connector.close()
