"""ERP export adapters: a declarative column map over a vendor's text export.

An export file is read once, read-only, and every field is mapped through a
named profile. A value that does not parse is rejected with its line number and
reason instead of being coerced, so a bad export is visible in the result.

The file is streamed line by line (:func:`iter_export`), never loaded whole: an
export of a general ledger is routinely hundreds of megabytes, and the memory
budget belongs to the caller. :func:`read_export` is the convenience form that
collects every batch for callers that do want one result object.

A profile is data, not code: the seven vendor profiles below are the ones this
build ships, and :func:`load_profile` reads another from a JSON record without a
code change.
"""

from __future__ import annotations

import codecs
import csv
import json
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Final

from omni.connectors.base import ConnectorError
from omni.rules.normalize import INVISIBLES, normalize_digits

#: The decimal separator an Arabic keyboard writes: U+066B, "Arabic decimal separator".
ARABIC_DECIMAL: Final[str] = "\u066b"
#: The thousands separator that goes with it: U+066C.
ARABIC_THOUSANDS: Final[str] = "\u066c"
#: A minus sign that is not a hyphen: U+2212 and the en dash a spreadsheet writes.
MINUS_SIGNS: Final[tuple[str, ...]] = ("\u2212", "\u2013")
#: Marks the shared invisible pattern does not cover: U+061C, "Arabic letter mark".
EXTRA_MARKS: Final[str] = "\u061c"
#: A thousands group holds exactly three digits; anything else is a broken shape.
GROUP_SIZE: Final[int] = 3
#: A grouped number needs at least two groups: one separator, two sides.
MIN_GROUPS: Final[int] = 2

CANONICAL_FIELDS = (
    "document_no",
    "line_no",
    "posting_date",
    "account_code",
    "account_name",
    "description",
    "debit",
    "credit",
    "amount",
    "currency",
    "tax_code",
    "cost_center",
)


@dataclass(frozen=True, slots=True)
class ErpProfile:
    """How one vendor's export writes its columns, dates and amounts."""

    name: str
    vendor: str
    delimiter: str
    encoding: str
    date_format: str
    decimal_separator: str
    thousands_separator: str
    columns: dict[str, str]
    amount_fields: tuple[str, ...] = ("debit", "credit", "amount")
    header_row: int = 0

    def to_dict(self) -> dict[str, Any]:
        """To dict."""
        return {
            "name": self.name,
            "vendor": self.vendor,
            "delimiter": self.delimiter,
            "encoding": self.encoding,
            "date_format": self.date_format,
            "decimal_separator": self.decimal_separator,
            "thousands_separator": self.thousands_separator,
            "columns": dict(self.columns),
            "amount_fields": list(self.amount_fields),
            "header_row": self.header_row,
        }


@dataclass(frozen=True, slots=True)
class RejectedRow:
    """One export row the adapter refused, with the reason."""

    line: int
    reason: str
    field: str

    def to_dict(self) -> dict[str, Any]:
        """To dict."""
        return {"line": self.line, "reason": self.reason, "field": self.field}


@dataclass(slots=True)
class ExportResult:
    """The mapped rows plus what did not map."""

    profile: str
    rows: list[dict[str, Any]] = field(default_factory=list)
    missing_fields: list[str] = field(default_factory=list)
    extra_headers: list[str] = field(default_factory=list)
    rejected: list[RejectedRow] = field(default_factory=list)
    header: list[str] = field(default_factory=list)

    def totals(self) -> dict[str, Decimal]:
        """Totals."""
        totals: dict[str, Decimal] = {}
        for row in self.rows:
            for key in ("debit", "credit", "amount"):
                value = row.get(key)
                if isinstance(value, Decimal):
                    totals[key] = totals.get(key, Decimal("0")) + value
        return totals


SAP_ALV = ErpProfile(
    name="sap-alv",
    vendor="SAP",
    delimiter=";",
    encoding="cp1252",
    date_format="%d.%m.%Y",
    decimal_separator=",",
    thousands_separator=".",
    columns={
        "document_no": "Belegnummer",
        "line_no": "Position",
        "posting_date": "Buchungsdatum",
        "account_code": "Kontonummer",
        "account_name": "Kontobezeichnung",
        "description": "Text",
        "debit": "Soll",
        "credit": "Haben",
        "currency": "Waehrung",
        "tax_code": "Steuerkennzeichen",
    },
)

NETSUITE = ErpProfile(
    name="netsuite-csv",
    vendor="NetSuite",
    delimiter=",",
    encoding="utf-8-sig",
    date_format="%m/%d/%Y",
    decimal_separator=".",
    thousands_separator=",",
    columns={
        "document_no": "Document Number",
        "line_no": "Line",
        "posting_date": "Date",
        "account_code": "Account",
        "account_name": "Account Name",
        "description": "Memo",
        "debit": "Debit",
        "credit": "Credit",
        "currency": "Currency",
    },
)

ODOO = ErpProfile(
    name="odoo-csv",
    vendor="Odoo",
    delimiter=";",
    encoding="utf-8-sig",
    date_format="%Y-%m-%d",
    decimal_separator=".",
    thousands_separator=",",
    columns={
        "document_no": "Move Name",
        "line_no": "Line Number",
        "posting_date": "Date",
        "account_code": "Account Code",
        "account_name": "Account Name",
        "description": "Label",
        "debit": "Debit",
        "credit": "Credit",
        "amount": "Balance",
        "currency": "Currency",
    },
)

ORACLE_EBS = ErpProfile(
    name="oracle-ebs",
    vendor="Oracle E-Business Suite",
    delimiter="|",
    encoding="utf-8",
    date_format="%d-%b-%y",
    decimal_separator=".",
    thousands_separator=",",
    columns={
        "document_no": "JE_HEADER_ID",
        "line_no": "JE_LINE_NUM",
        "posting_date": "EFFECTIVE_DATE",
        "account_code": "CODE_COMBINATION_ID",
        "account_name": "ACCOUNT_NAME",
        "description": "DESCRIPTION",
        "debit": "ACCOUNTED_DR",
        "credit": "ACCOUNTED_CR",
        "currency": "CURRENCY_CODE",
    },
)

QUICKBOOKS = ErpProfile(
    name="quickbooks-csv",
    vendor="QuickBooks Online",
    delimiter=",",
    encoding="utf-8-sig",
    date_format="%m/%d/%Y",
    decimal_separator=".",
    thousands_separator=",",
    columns={
        "document_no": "Num",
        "posting_date": "Date",
        "account_code": "Account Code",
        "account_name": "Account Name",
        "description": "Memo",
        "debit": "Debit",
        "credit": "Credit",
        "currency": "Currency",
    },
)

XERO = ErpProfile(
    name="xero-csv",
    vendor="Xero",
    delimiter=",",
    encoding="utf-8-sig",
    date_format="%d %b %Y",
    decimal_separator=".",
    thousands_separator=",",
    columns={
        "document_no": "Narration",
        "posting_date": "Date",
        "description": "Description",
        "account_code": "Account Code",
        "account_name": "Account Name",
        "debit": "Debit",
        "credit": "Credit",
        "tax_code": "Tax Rate",
        "currency": "Currency",
    },
)

DYNAMICS = ErpProfile(
    name="dynamics365-csv",
    vendor="Microsoft Dynamics 365 Finance",
    delimiter=",",
    encoding="utf-8-sig",
    date_format="%Y-%m-%d",
    decimal_separator=".",
    thousands_separator=",",
    columns={
        "document_no": "Voucher",
        "line_no": "Line number",
        "posting_date": "Date",
        "account_code": "Main account",
        "account_name": "Account name",
        "description": "Text",
        "debit": "Debit",
        "credit": "Credit",
        "currency": "Currency",
    },
)

ERP_ADAPTERS: dict[str, ErpProfile] = {
    profile.name: profile
    for profile in (SAP_ALV, NETSUITE, ODOO, ORACLE_EBS, QUICKBOOKS, XERO, DYNAMICS)
}

#: How many data rows one streaming batch carries unless the caller chooses.
DEFAULT_EXPORT_BATCH: Final[int] = 5000

#: The keys a profile record must carry to be loadable from JSON.
PROFILE_KEYS: Final[tuple[str, ...]] = (
    "name",
    "vendor",
    "delimiter",
    "encoding",
    "date_format",
    "decimal_separator",
    "thousands_separator",
    "columns",
)


def register_adapter(profile: ErpProfile) -> ErpProfile:
    """Add an adapter to the plugin registry."""
    if profile.name in ERP_ADAPTERS:
        raise ConnectorError(
            "an adapter is already registered under this name",
            code="OMNI-CON-013",
            context={"name": profile.name},
        )
    ERP_ADAPTERS[profile.name] = profile
    return profile


def get_adapter(name: str) -> ErpProfile:
    """Look an adapter up by name."""
    profile = ERP_ADAPTERS.get(name)
    if profile is None:
        raise ConnectorError(
            "no ERP adapter is registered under this name",
            code="OMNI-CON-014",
            context={"name": name, "known": sorted(ERP_ADAPTERS)},
        )
    return profile


def _normalise_number_text(text: str, profile: ErpProfile) -> str:
    """Fold the digit sets and the invisible marks an Arabic export writes.

    Windows in an Arabic locale writes ``١٢٣٤`` for 1234, wraps a number in right
    to left marks (U+200F), writes U+2212 where a hyphen goes, and uses U+066B and
    U+066C as its decimal and thousands separators. None of that changes the
    value, and the product's own number reader folds the same characters
    (:mod:`omni.normalization.numbers`). Left alone here, every one of them
    refused a number that is a number, with "the amount is not a number".
    """
    folded = normalize_digits(INVISIBLES.sub("", text).replace(EXTRA_MARKS, ""))
    folded = folded.replace(ARABIC_DECIMAL, profile.decimal_separator or ".")
    folded = folded.replace(ARABIC_THOUSANDS, profile.thousands_separator or "")
    for sign in MINUS_SIGNS:
        folded = folded.replace(sign, "-")
    return folded


def parse_amount(text: str, profile: ErpProfile) -> Decimal:
    """Turn an export amount into an exact Decimal, or refuse it."""
    raw = _normalise_number_text(text, profile).strip()
    if not raw:
        raise ConnectorError("the amount is empty", code="OMNI-CON-015", context={"text": text})
    if raw in {"-", "--"}:
        # SAP ALV writes a dash where a posting has no value on that side.
        return Decimal("0")
    negative = (raw.startswith("(") and raw.endswith(")")) or raw.endswith("-")
    cleaned = raw.strip("()").rstrip("-").strip()
    cleaned = cleaned.replace("\xa0", "").replace(" ", "")
    _check_separator_order(cleaned, profile, original=raw)
    _check_grouping(cleaned, profile, original=raw)
    if profile.thousands_separator:
        cleaned = cleaned.replace(profile.thousands_separator, "")
    if profile.decimal_separator != ".":
        cleaned = cleaned.replace(profile.decimal_separator, ".")
    try:
        value = Decimal(cleaned)
    except InvalidOperation as exc:
        raise ConnectorError(
            "the amount is not a number", code="OMNI-CON-015", context={"text": text}
        ) from exc
    return -value if negative and value > 0 else value


def _check_separator_order(text: str, profile: ErpProfile, *, original: str = "") -> None:
    """Refuse a value whose separators are not in the profile's order.

    ``12.345,67`` read with a profile that says "." is the decimal separator is not
    a number this profile can read: the comma comes after the point, so the value
    is written the other way round. Removing the separators first would turn
    12345.67 into 12.34567 and import it without a word, so the order is checked
    before anything is removed.
    """
    point = profile.decimal_separator
    group = profile.thousands_separator
    if not point or not group or point == group:
        return
    first_point = text.find(point)
    if first_point < 0:
        return
    if text.find(point, first_point + 1) >= 0:
        raise ConnectorError(
            "the amount holds its decimal separator more than once",
            code="OMNI-CON-015",
            context={"text": original or text},
        )
    if text.find(group, first_point) >= 0:
        raise ConnectorError(
            "the amount holds a thousands separator after its decimal separator, so it is "
            "written in another format",
            code="OMNI-CON-015",
            context={
                "text": original or text,
                "decimal_separator": point,
                "thousands_separator": group,
            },
        )


def _check_grouping(text: str, profile: ErpProfile, *, original: str = "") -> None:
    """Refuse a thousands separator whose groups are not three digits each.

    ``12,34`` read with a profile that says "," groups thousands was not refused:
    the comma was removed and the row imported as 1234, a hundredfold money error
    nobody would see. The shape is what a file written with a comma decimal
    separator looks like when it is read under the wrong profile, so the reader
    refuses it and names both ways out instead of guessing. The product's own
    number reader treats the same shape as broken
    (:data:`omni.normalization.numbers.GROUP_SIZE`).
    """
    group = profile.thousands_separator
    if not group:
        return
    integer = (
        text.split(profile.decimal_separator, maxsplit=1)[0] if profile.decimal_separator else text
    )
    groups = integer.split(group)
    if len(groups) < MIN_GROUPS:
        return
    if 1 <= len(groups[0]) <= GROUP_SIZE and all(len(part) == GROUP_SIZE for part in groups[1:]):
        return
    raise ConnectorError(
        f"الرقم «{original or text}» فيه فاصل آلاف مش مقسوم ٣ أرقام بعد الفاصل "
        f"({', '.join(repr(part) for part in groups)}): يا إما الملف متصدّر من ويندوز "
        "عربي وبيستعمل الفاصلة كعلامة عشرية (غيّر بروفايل الـERP لواحد بيقرا الفاصلة "
        "كعشري، زي SAP)، يا إما الخلية نفسها غلط — صحّحها في الملف. "
        "المستورد مش هيخمّن القيمة.",
        code="OMNI-CON-015",
        context={
            "text": original or text,
            "thousands_separator": group,
            "decimal_separator": profile.decimal_separator,
            "groups": groups,
            "group_size": GROUP_SIZE,
        },
    )


def parse_line_no(text: str) -> int | None:
    """Read an export line number, or refuse it by name.

    An export written out of a spreadsheet writes ``1.0`` where the column is a
    line number, because the column is a float there. That is the same line as
    ``1``, so it is read as one; anything with a real fraction is refused as a
    rejected row instead of ending the whole read with a bare ``ValueError``.
    """
    raw = text.strip()
    if not raw:
        return None
    try:
        return int(raw)
    except ValueError:
        pass
    try:
        number = Decimal(raw.replace(",", "."))
    except InvalidOperation as exc:
        raise ConnectorError(
            "the line number is not a whole number", code="OMNI-CON-015", context={"text": text}
        ) from exc
    if number != number.to_integral_value():
        raise ConnectorError(
            "the line number has a fraction", code="OMNI-CON-015", context={"text": text}
        )
    return int(number)


def parse_date(text: str, profile: ErpProfile) -> str:
    """Turn an export date into an ISO date, or refuse it."""
    raw = _normalise_number_text(text, profile).strip()
    if not raw:
        raise ConnectorError("the date is empty", code="OMNI-CON-016", context={"text": text})
    try:
        # An ERP export date carries no zone; the profile names its layout.
        parsed = datetime.strptime(raw, profile.date_format)  # noqa: DTZ007
        return parsed.date().isoformat()
    except ValueError as exc:
        raise ConnectorError(
            "the date is not in the profile's format",
            code="OMNI-CON-016",
            context={"text": text, "format": profile.date_format},
        ) from exc


def _map_row(
    cells: list[str],
    positions: Mapping[str, int],
    profile: ErpProfile,
    line: int,
) -> tuple[dict[str, Any] | None, RejectedRow | None]:
    """Map one export row, or name the field that refused it."""
    record: dict[str, Any] = {}
    for canonical, position in positions.items():
        value = cells[position].strip() if position < len(cells) else ""
        try:
            if canonical in profile.amount_fields:
                record[canonical] = parse_amount(value, profile) if value else Decimal("0")
            elif canonical == "posting_date":
                record[canonical] = parse_date(value, profile)
            elif canonical == "line_no":
                record[canonical] = parse_line_no(value)
            else:
                record[canonical] = value or None
        except ConnectorError as error:
            return None, RejectedRow(line=line, reason=str(error), field=canonical)
    return record, None


@dataclass(slots=True)
class ExportBatch:
    """One bounded read of an export: its rows, its refusals, and where it started."""

    index: int
    first_line: int
    rows: list[dict[str, Any]] = field(default_factory=list)
    rejected: list[RejectedRow] = field(default_factory=list)
    header: list[str] = field(default_factory=list)
    missing_fields: list[str] = field(default_factory=list)
    extra_headers: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        """Serialise for a report; the rows are left to the caller."""
        return {
            "index": self.index,
            "first_line": self.first_line,
            "rows": len(self.rows),
            "rejected": [row.to_dict() for row in self.rejected],
            "missing_fields": list(self.missing_fields),
            "extra_headers": list(self.extra_headers),
        }


#: The byte order mark as the text decoders hand it back: ``utf-8`` reads the three
#: bytes as one character, and a single-byte codec such as ``cp1252`` reads them as
#: three, which is what a SAP export saved as UTF-8 looks like under its own
#: profile. Either way it is the mark, not part of the first column's name.
BOM_TEXTS: Final[tuple[str, ...]] = ("\ufeff", "\xef\xbb\xbf")


def _strip_bom(cell: str) -> str:
    """Drop a byte order mark from the front of one header cell."""
    text = cell
    for mark in BOM_TEXTS:
        while text.startswith(mark):
            text = text[len(mark) :]
    return text


def _header_mapping(
    cells: list[str], profile: ErpProfile
) -> tuple[list[str], dict[str, int], list[str], list[str]]:
    """Map one export header row: what matched, what is missing, what is extra."""
    # A UTF-8 export read with a profile whose encoding is not ``utf-8-sig`` keeps
    # the byte order mark in front of the first header, and every field would then
    # be reported missing while the rows were still imported without it.
    header = [_strip_bom(cell.strip()) for cell in cells]
    by_source = {source: canonical for canonical, source in profile.columns.items()}
    positions: dict[str, int] = {}
    extra: list[str] = []
    for position, cell in enumerate(header):
        canonical = by_source.get(cell)
        if canonical is None:
            extra.append(cell)
        else:
            positions[canonical] = position
    missing = [name for name in profile.columns if name not in positions]
    return header, positions, missing, extra


def _read_cells(file_path: Path, profile: ErpProfile) -> Iterator[tuple[int, list[str]]]:
    """Yield ``(line number, cells)`` for one export, converting read errors.

    Decoding happens here and nowhere else, so a file that is not in the profile's
    encoding is refused with the encoding's name instead of surfacing as a
    ``UnicodeDecodeError`` from the middle of a loop.
    """
    try:
        handle = file_path.open("r", encoding=profile.encoding, newline="")
    except LookupError as error:
        raise ConnectorError(
            "the profile names an encoding this build does not know",
            code="OMNI-CON-023",
            context={"encoding": profile.encoding},
        ) from error
    with handle:
        reader = csv.reader(handle, delimiter=profile.delimiter)
        line = 0
        try:
            for cells in reader:
                line += 1
                yield line, cells
        except UnicodeDecodeError as error:
            raise ConnectorError(
                "the export file is not in the profile's encoding",
                code="OMNI-CON-018",
                context={"path": str(file_path), "encoding": profile.encoding, "line": line},
            ) from error
        except csv.Error as error:
            raise ConnectorError(
                "the export file is not readable as delimited text",
                code="OMNI-CON-019",
                context={"path": str(file_path), "line": line, "reason": str(error)},
            ) from error


def iter_export(
    path: Path, profile: ErpProfile, *, batch_size: int = DEFAULT_EXPORT_BATCH
) -> Iterator[ExportBatch]:
    """Stream one export file through a profile, one bounded batch at a time.

    The file is read line by line, so peak memory follows ``batch_size`` rather
    than the file size. A value that does not parse rejects its own row with the
    line number and the field; the batch still arrives, and the caller can refuse
    the import on a non-empty ``rejected`` list.

    A header-only file yields one batch carrying the header mapping and no rows,
    which is how ``missing_fields`` and ``extra_headers`` reach a caller before
    any data is read.
    """
    if batch_size < 1:
        raise ConnectorError(
            "a batch size must be at least one row",
            code="OMNI-CON-024",
            context={"batch_size": batch_size},
        )
    file_path = Path(path)
    if not file_path.exists():
        raise ConnectorError(
            "the export file does not exist", code="OMNI-CON-017", context={"path": str(file_path)}
        )
    state = ExportBatch(index=0, first_line=0)
    saw_header = False
    for line, cells in _read_cells(file_path, profile):
        if line <= profile.header_row:
            continue
        if not saw_header:
            if not any(cell.strip() for cell in cells):
                # A blank line before the header is not the header. Taking it for
                # one maps no field at all and imports every data row as an empty
                # record, with nothing rejected.
                continue
            saw_header = True
            (
                state.header,
                positions,
                state.missing_fields,
                state.extra_headers,
            ) = _header_mapping(cells, profile)
            continue
        if not any(cell.strip() for cell in cells):
            continue
        if not state.rows and not state.rejected:
            state.first_line = line
        record, refusal = _map_row(cells, positions, profile, line)
        if refusal is None and record is not None:
            state.rows.append(record)
        elif refusal is not None:
            state.rejected.append(refusal)
        if len(state.rows) + len(state.rejected) >= batch_size:
            yield state
            state = ExportBatch(index=state.index + 1, first_line=0)
    if not saw_header:
        raise ConnectorError(
            "the export file is empty", code="OMNI-CON-019", context={"path": str(file_path)}
        )
    if state.rows or state.rejected or state.index == 0:
        yield state


def read_export(path: Path, profile: ErpProfile) -> ExportResult:
    """Read one export file through a profile, rejecting what does not parse."""
    result = ExportResult(profile=profile.name)
    first = True
    for batch in iter_export(path, profile):
        if first:
            result.header = list(batch.header)
            result.missing_fields = list(batch.missing_fields)
            result.extra_headers = list(batch.extra_headers)
            first = False
        result.rows.extend(batch.rows)
        result.rejected.extend(batch.rejected)
    return result


def load_profile(data: Mapping[str, Any]) -> ErpProfile:
    """Build a profile from a record, so a new vendor needs no code change.

    A record that names a canonical field this build does not have is refused by
    name (``OMNI-CON-022``) instead of being mapped to nothing, because a silent
    drop is exactly the drift the profile exists to prevent.
    """
    missing = [key for key in PROFILE_KEYS if key not in data]
    if missing:
        raise ConnectorError(
            "the profile record is missing a field",
            code="OMNI-CON-021",
            context={"missing": missing, "required": list(PROFILE_KEYS)},
        )
    raw_columns = data["columns"]
    if not isinstance(raw_columns, Mapping):
        raise ConnectorError(
            "the profile's columns must be a mapping of field to header",
            code="OMNI-CON-021",
            context={"columns_type": type(raw_columns).__name__},
        )
    unknown = sorted(str(name) for name in raw_columns if name not in CANONICAL_FIELDS)
    if unknown:
        raise ConnectorError(
            "the profile maps a field this build does not have",
            code="OMNI-CON-022",
            context={"unknown": unknown, "known": list(CANONICAL_FIELDS)},
        )
    delimiter = str(data["delimiter"])
    if len(delimiter) != 1:
        raise ConnectorError(
            "the delimiter must be exactly one character",
            code="OMNI-CON-023",
            context={"delimiter": delimiter},
        )
    encoding = str(data["encoding"])
    try:
        codecs.lookup(encoding)
    except LookupError as error:
        raise ConnectorError(
            "the profile names an encoding this build does not know",
            code="OMNI-CON-023",
            context={"encoding": encoding},
        ) from error
    amount_fields = tuple(
        str(name) for name in data.get("amount_fields", ("debit", "credit", "amount"))
    )
    unknown_amounts = [name for name in amount_fields if name not in CANONICAL_FIELDS]
    if unknown_amounts:
        raise ConnectorError(
            "an amount field names a field this build does not have",
            code="OMNI-CON-022",
            context={"unknown": unknown_amounts, "known": list(CANONICAL_FIELDS)},
        )
    header_row = int(data.get("header_row", 0))
    if header_row < 0:
        raise ConnectorError(
            "the header row cannot be negative",
            code="OMNI-CON-023",
            context={"header_row": header_row},
        )
    return ErpProfile(
        name=str(data["name"]),
        vendor=str(data["vendor"]),
        delimiter=delimiter,
        encoding=encoding,
        date_format=str(data["date_format"]),
        decimal_separator=str(data["decimal_separator"]),
        thousands_separator=str(data["thousands_separator"]),
        columns={str(canonical): str(source) for canonical, source in raw_columns.items()},
        amount_fields=amount_fields,
        header_row=header_row,
    )


def profile_from_json(path: Path) -> ErpProfile:
    """Read a profile from a JSON file, reporting a file that is not one."""
    source = Path(path)
    if not source.is_file():
        raise ConnectorError(
            "the profile file does not exist",
            code="OMNI-CON-021",
            context={"path": str(source)},
        )
    try:
        data = json.loads(source.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise ConnectorError(
            "the profile file is not JSON",
            code="OMNI-CON-021",
            context={"path": str(source), "reason": str(error)},
        ) from error
    if not isinstance(data, Mapping):
        raise ConnectorError(
            "the profile file is not a profile record",
            code="OMNI-CON-021",
            context={"path": str(source)},
        )
    return load_profile(data)
