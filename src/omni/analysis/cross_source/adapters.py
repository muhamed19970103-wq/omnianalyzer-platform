"""Reading one entity out of a spreadsheet row, a PDF block and a database row.

The three sources disagree about almost everything except the entity. A
spreadsheet column is called «اسم الشركة» in one client's workbook and
``customer_name`` in another; a PDF prints «الرقم الضريبي: 123-456-789» on one
line; a database row arrives with the column names the ERP happened to use. This
module maps all three onto :class:`~omni.analysis.cross_source.records.EntityRecord`
and returns, next to the record, an :class:`ExtractionReport` that says what the
source actually offered: which fields were found, which were missing, which
columns nobody recognised, and every value that needed a decision (an amount read
from a float cell, two columns claiming the same field).

That report is half the value. A reconciliation that silently read an empty
column as an empty name would report "no match" for a record it never really read.

Nothing here opens a file. Bytes stay with ``omni.readers``, ``omni.extract`` and
``omni.connectors``; this layer takes what they produced.
"""

from __future__ import annotations

import math
import re
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Final

from omni.analysis.cross_source.amounts import parse_amount
from omni.analysis.cross_source.records import (
    EntityRecord,
    Identifier,
    IdentifierKind,
    SourceKind,
    SourceStamp,
)
from omni.core.exceptions import OmniValueError
from omni.rules.normalize import fold
from omni.values.money import CURRENCIES
from omni.values.text import fold_digits

#: Every column name the adapters recognise, per record field. Arabic names are
#: written as a client writes them; folding makes the alef and ta-marbuta forms
#: equivalent, so one spelling covers its variants.
FIELD_ALIASES: Final[dict[str, tuple[str, ...]]] = {
    "name": (
        "name",
        "company",
        "company name",
        "entity",
        "entity name",
        "party",
        "party name",
        "client",
        "client name",
        "customer",
        "customer name",
        "supplier",
        "supplier name",
        "vendor",
        "vendor name",
        "account name",
        "اسم",
        "الاسم",
        "اسم الشركة",
        "اسم المنشأة",
        "اسم المؤسسة",
        "المنشأة",
        "المؤسسة",
        "اسم العميل",
        "اسم المورد",
        "اسم الحساب",
        "اسم الطرف",
    ),
    "alias": (
        "trade name",
        "dba",
        "alias",
        "الاسم التجاري",
        "اسم تجاري",
    ),
    "tax_id": (
        "tax id",
        "tax number",
        "tax no",
        "tax registration number",
        "trn",
        "tin",
        "vat no",
        "vat number",
        "vat",
        "الرقم الضريبي",
        "رقم الضريبة",
        "الملف الضريبي",
        "رقم الملف الضريبي",
        "البطاقة الضريبية",
        "رقم البطاقة الضريبية",
    ),
    "national_id": (
        "national id",
        "national number",
        "nid",
        "الرقم القومي",
        "رقم الهوية",
        "الهوية",
    ),
    "commercial_registry": (
        "commercial registry",
        "commercial register",
        "cr",
        "cr no",
        "cr number",
        "السجل التجاري",
        "رقم السجل التجاري",
    ),
    "iban": (
        "iban",
        "iban no",
        "bank iban",
        "الآيبان",
        "رقم الآيبان",
    ),
    "account_no": (
        "account no",
        "account number",
        "account",
        "acct",
        "acct no",
        "bank account",
        "رقم الحساب",
        "رقم الحساب البنكي",
    ),
    "customer_no": (
        "customer no",
        "customer id",
        "customer code",
        "client code",
        "account code",
        "كود العميل",
        "رقم العميل",
        "كود الحساب",
        "كود",
    ),
    "phone": (
        "phone",
        "phone no",
        "phone number",
        "mobile",
        "mobile no",
        "tel",
        "telephone",
        "الهاتف",
        "هاتف",
        "تليفون",
        "الموبايل",
        "الجوال",
        "رقم الهاتف",
        "رقم الموبايل",
    ),
    "email": (
        "email",
        "e mail",
        "mail",
        "البريد الإلكتروني",
        "البريد",
        "الايميل",
    ),
    "address": (
        "address",
        "addr",
        "street",
        "location",
        "العنوان",
        "عنوان",
        "العنوان بالتفصيل",
    ),
    "amount": (
        "amount",
        "total",
        "value",
        "net",
        "gross",
        "balance",
        "المبلغ",
        "القيمة",
        "الإجمالي",
        "الصافي",
        "الرصيد",
    ),
    "currency": ("currency", "ccy", "cur", "العملة"),
}

#: The identifier fields, in the order they are read.
_IDENTIFIER_FIELDS: Final[tuple[tuple[str, IdentifierKind], ...]] = (
    ("tax_id", IdentifierKind.TAX_ID),
    ("national_id", IdentifierKind.NATIONAL_ID),
    ("commercial_registry", IdentifierKind.COMMERCIAL_REGISTRY),
    ("iban", IdentifierKind.IBAN),
    ("account_no", IdentifierKind.ACCOUNT_NO),
    ("customer_no", IdentifierKind.CUSTOMER_NO),
)

#: A record with neither a name nor an identifier cannot be reconciled at all.
_REQUIRED: Final[tuple[str, ...]] = ("name",)

#: Direction and byte-order marks a PDF or a spreadsheet leaves inside a cell.
_INVISIBLE: Final[re.Pattern[str]] = re.compile(r"[\u200b-\u200f\u202a-\u202e\ufeff\u00a0]")
#: ``label: value`` or ``label = value``. The full-width colon is what a Word
#: export prints, so it separates a label here too.
_LABEL_LINE: Final[re.Pattern[str]] = re.compile(
    "^(?P<label>[^:\uff1a=]{2,60})[:\uff1a=]\\s*(?P<value>.*)$"
)
#: A label and a value with no separator, split at a run of two or more spaces.
_WIDE_GAP: Final[re.Pattern[str]] = re.compile(r"\s{2,}")

#: How an identifier looks when its label did not survive extraction. A scanned
#: invoice loses the words before a number long before it loses the number, so the
#: shape is the only thing left to read it by. The lookarounds keep a nine-digit
#: amount from being read as a tax number out of the middle of a longer number.
_TEXT_PATTERNS: Final[tuple[tuple[str, re.Pattern[str]], ...]] = (
    ("tax_id", re.compile(r"(?<![\d.,])(\d{3}[-\s]?\d{3}[-\s]?\d{3})(?![\d.,])")),
    (
        "email",
        re.compile(r"([A-Za-z0-9._%+\-]{1,64}@(?:[A-Za-z0-9\-]{1,63}\.){1,8}[A-Za-z]{2,24})"),
    ),
    ("iban", re.compile(r"\b(EG\d{2}[A-Z0-9]{4,25})\b")),
)

#: The fields a shape can identify, in the order they are looked for.
_INFERABLE_FIELDS: Final[tuple[str, ...]] = ("tax_id", "phone", "email", "iban")

#: An Egyptian mobile number is eleven digits and starts with one of these.
_MOBILE_DIGITS: Final[int] = 11
#: The same number with the country code in front of it.
_MOBILE_WITH_COUNTRY: Final[int] = 12
#: Egypt's country code, and how many digits it adds.
_COUNTRY_CODE: Final[str] = "20"
_COUNTRY_CODE_DIGITS: Final[int] = 2
#: The prefixes a mobile number starts with, after the leading zero.
_MOBILE_PREFIXES: Final[str] = "0125"

#: An identifier is printed on a short line; anything longer is prose or a blob of
#: characters that a shape should not be run over.
_LONGEST_IDENTIFIER_LINE: Final[int] = 500

#: A run of digits that may be a phone number, spaces, dashes and brackets included:
#: a printed number is grouped, and the groups are not part of it.
_PHONE_CANDIDATE: Final[re.Pattern[str]] = re.compile(
    r"(?<![\d+])(\+?[\d][\d\s\-()]{7,17}[\d])(?![\d])"
)


def _as_phone(candidate: str) -> str:
    """The number as one line when it is a mobile number, or empty when it is not.

    The shape of a mobile number is the one thing left when the label is gone, but a
    run of digits with separators is not a phone number by itself: an invoice number
    and a tax number look the same to a pattern. So the digits are checked for the
    length and the prefix a mobile number has, and anything else is left alone.
    """
    digits = re.sub(r"\D", "", candidate)
    if digits.startswith("00"):
        digits = digits[_COUNTRY_CODE_DIGITS:]
    if digits.startswith(_COUNTRY_CODE) and len(digits) == _MOBILE_WITH_COUNTRY:
        digits = f"0{digits[_COUNTRY_CODE_DIGITS:]}"
    if (
        len(digits) == _MOBILE_DIGITS
        and digits[0] == "0"
        and digits[1] == "1"
        and digits[2] in _MOBILE_PREFIXES
    ):
        return digits
    return ""


#: Separates a coded warning from the sentence behind it.
_WARNING_ENGLISH_SEPARATOR: Final[str] = " | "

#: Characters that would break a coded warning's payload, replaced inside it only.
_PAYLOAD_UNSAFE: Final[re.Pattern[str]] = re.compile(r"[=|:\n]")


def _payload_safe(value: str) -> str:
    """A value that can sit inside a coded warning without breaking its shape."""
    return _PAYLOAD_UNSAFE.sub(" ", value)


def _coded(code: str, payload: str, english: str) -> str:
    """A warning the screen can translate, with its English sentence kept behind it.

    The screen shows a warning it does not recognise as its own text, so a coded
    warning that dropped its sentence would leave an Arabic reader with a code. The
    code comes first and the sentence after the separator: a reader that knows the
    code splits on it, and one that does not still has a sentence to show.
    """
    return f"{code}:{payload}{_WARNING_ENGLISH_SEPARATOR}{english}"


#: A line that prints money: a decimal pair, or a currency word beside the number.
_MONEY_LINE: Final[re.Pattern[str]] = re.compile(
    r"[\d\u0660-\u0669]\s*[.,]\s*\d{2}\b|ج\.?م|جنيه|EGP|USD|EUR|ريال|درهم|SAR|AED", re.UNICODE
)


def _infer_from_text(
    text: str, values: Mapping[str, str]
) -> tuple[dict[str, str], tuple[str, ...], list[str]]:
    """Read an identifier from the text alone, when its label did not survive.

    Only a field no label filled is looked for, and only when exactly one value on
    the page fits its shape: two candidates mean the page does not say which number
    belongs to the entity, and guessing would put another company's tax number on
    this record. A line that prints money is skipped, because a nine-digit amount and
    a nine-digit tax number are the same shape. Every value read this way is reported
    with the line it came from, so the decision log shows it was read by shape.
    """
    found: dict[str, str] = {}
    inferred: list[str] = []
    warnings: list[str] = []
    lines = _lines(text)
    patterns = dict(_TEXT_PATTERNS)
    for field_name in _INFERABLE_FIELDS:
        if values.get(field_name):
            continue
        pattern = patterns.get(field_name)
        if pattern is None and field_name != "phone":
            continue
        candidates: dict[str, int] = {}
        for number, line in enumerate(lines, start=1):
            if len(line) > _LONGEST_IDENTIFIER_LINE:
                continue
            if field_name != "iban" and _MONEY_LINE.search(line):
                continue
            folded_line = fold_digits(line)
            if pattern is None:
                for match in _PHONE_CANDIDATE.finditer(folded_line):
                    value = _as_phone(match.group(1))
                    if value:
                        candidates.setdefault(value, number)
                continue
            for match in pattern.finditer(folded_line):
                candidates.setdefault(match.group(1), number)
        if len(candidates) != 1:
            continue
        value, line_number = next(iter(candidates.items()))
        found[field_name] = value
        inferred.append(field_name)
        warnings.append(
            _coded(
                "inferred_shape",
                f"{_payload_safe(field_name)}={_payload_safe(value)}@{line_number}",
                f"{field_name} {value!r} was read by its shape on line {line_number}, "
                f"with no label beside it",
            )
        )
    return found, tuple(inferred), warnings


#: Separators a column header may carry and a person does not read.
_HEADER_SEPARATORS: Final[re.Pattern[str]] = re.compile(r"[^\w\s]|_", re.UNICODE)


def _folded(value: str) -> str:
    """A column or label name folded the way the comparison keys are folded.

    ``fold`` folds the letters and the digits but keeps the punctuation, so
    ``tax_id``, ``tax-id`` and ``tax id`` would be three different headers; the
    separators are turned into spaces here, before the lookup. The result is
    lower-cased, because one system writes ``Company`` and another ``company`` and
    both name the same field.
    """
    cleaned = _HEADER_SEPARATORS.sub(" ", fold(value))
    return " ".join(cleaned.split()).casefold()


#: Folded alias -> field, built once so a row of fifty columns costs one lookup.
_ALIAS_TO_FIELD: Final[dict[str, str]] = {
    _folded(alias): name for name, aliases in FIELD_ALIASES.items() for alias in aliases
}

#: Folded aliases longest first, so «رقم الملف الضريبي» wins over «الملف الضريبي».
_ALIASES_LONGEST_FIRST: Final[tuple[tuple[str, str], ...]] = tuple(
    sorted(_ALIAS_TO_FIELD.items(), key=lambda item: -len(item[0]))
)

#: How many leading words the longest printed label spans. Bounding the label search
#: by this keeps splitting one line linear in its length instead of quadratic.
_MAX_ALIAS_WORDS: Final[int] = max(len(alias.split()) for alias, _ in _ALIASES_LONGEST_FIRST)

#: How much of a known label has to be present in a header before it is read as that
#: field: every word of the label, once the header carries extra words («الرقم
#: الضريبي للعميل»), or most of them, once the header drops or reorders one.
_MIN_ALIAS_COVERAGE: Final[float] = 0.6
#: Two fields within this distance of each other are a tie, and a tie is not read.
_RESEMBLANCE_MARGIN: Final[float] = 0.05


def _field_by_resemblance(folded: str) -> str | None:
    """The field a header resembles, when one field clearly wins and only then.

    A client's workbook says «الرقم الضريبي للعميل» or ``Tax Registration No.`` and
    the alias list has «الرقم الضريبي» and ``tax registration number``: the field is
    obvious to a person and was invisible to an exact lookup. So a header that missed
    every alias is compared to them on words, and the field whose label is covered
    most is taken.

    Two fields that fit about equally well are a tie, and a tie is not guessed: a
    column read as the wrong field is worse than a column left unmapped and reported,
    because the wrong field silently decides a match.
    """
    tokens = set(folded.split())
    if not tokens:
        return None
    coverage: dict[str, float] = {}
    for alias, name in _ALIASES_LONGEST_FIRST:
        alias_tokens = set(alias.split())
        shared = tokens & alias_tokens
        if not shared:
            continue
        score = len(shared) / len(alias_tokens)
        if score < _MIN_ALIAS_COVERAGE:
            continue
        coverage[name] = max(coverage.get(name, 0.0), score)
    if not coverage:
        return None
    best = max(coverage.values())
    winners = [name for name, score in coverage.items() if best - score <= _RESEMBLANCE_MARGIN]
    if len(winners) != 1:
        return None
    return winners[0]


def _field_of_header(column: object, by_column: Mapping[str, str]) -> tuple[str | None, bool]:
    """The field a column header names, and whether it was read by resemblance."""
    explicit = by_column.get(str(column))
    if explicit is not None:
        return explicit, False
    folded = _folded(str(column))
    direct = _ALIAS_TO_FIELD.get(folded)
    if direct is not None:
        return direct, False
    return _field_by_resemblance(folded), True


@dataclass(frozen=True, slots=True)
class ExtractionReport:
    """What a source actually offered, so a thin record is never a silent one."""

    source: SourceStamp
    record_id: str
    found: tuple[str, ...] = ()
    missing: tuple[str, ...] = ()
    unmapped_columns: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()
    amount_from_float: bool = False
    inferred: tuple[str, ...] = ()

    @property
    def complete(self) -> bool:
        """Whether every field the record needs was found."""
        return not self.missing

    @property
    def fields_read(self) -> int:
        """How many fields this source contributed."""
        return len(self.found)

    def to_dict(self) -> dict[str, object]:
        """A JSON-ready view for the decision log."""
        return {
            "source": self.source.to_dict(),
            "record_id": self.record_id,
            "found": list(self.found),
            "missing": list(self.missing),
            "unmapped_columns": list(self.unmapped_columns),
            "warnings": list(self.warnings),
            "amount_from_float": self.amount_from_float,
            "inferred": list(self.inferred),
            "complete": self.complete,
        }


def _text(value: object) -> str:
    """A cell value as the text the source meant, never ``nan`` or ``123.0``."""
    if value is None or isinstance(value, bool):
        return ""
    if isinstance(value, float):
        if math.isnan(value) or math.isinf(value):
            return ""
        return str(int(value)) if value.is_integer() else repr(value)
    if isinstance(value, Decimal):
        return format(value, "f")
    return _INVISIBLE.sub("", str(value)).strip()


def _amount(
    value: object, currency: str, column: str = "amount"
) -> tuple[Decimal | None, str, bool, list[str]]:
    """Read an amount cell exactly, and say when it came from a float."""
    warnings: list[str] = []
    if value is None or isinstance(value, bool) or (isinstance(value, str) and not value.strip()):
        return None, "", False, warnings
    if isinstance(value, (int, Decimal)) and not isinstance(value, bool):
        return Decimal(value), currency, False, warnings
    if isinstance(value, float):
        if math.isnan(value) or math.isinf(value):
            return None, "", False, warnings
        warnings.append(
            _coded(
                "float",
                _payload_safe(column),
                "the amount cell is a binary float; it was converted through its shortest "
                "decimal form, so the source value should be checked against the document",
            )
        )
        return Decimal(repr(value)), currency, True, warnings
    try:
        reading = parse_amount(str(value), currency=currency)
    except OmniValueError:
        warnings.append(
            _coded(
                "amount",
                f"{_payload_safe(column)}={_payload_safe(str(value))}",
                f"the amount cell holds no number ({str(value)!r}); the amount was left empty",
            )
        )
        return None, currency, False, warnings
    return reading.amount, reading.currency or currency, False, warnings


def report_warnings(report: Any) -> tuple[str, ...]:
    """تحذيرات تقرير المحوّل بأكواد الشاشة: ناقص، عمود مش مفهوم، وتحذيرات الحقول.

    الصيغة في مكان واحد، فمسار المقارنة ومسار السجل بيقروا نفس الأكواد،
    والشاشة بتترجمها في مكان واحد.
    """
    found: list[str] = []
    if report.missing:
        found.append("missing:" + ",".join(report.missing))
    if report.unmapped_columns:
        found.append("unmapped:" + ",".join(report.unmapped_columns))
    found.extend(report.warnings)
    return tuple(dict.fromkeys(found))


def from_mapping(
    row: Mapping[str, object],
    *,
    source: SourceStamp,
    record_id: str = "",
    field_map: Mapping[str, str] | None = None,
) -> tuple[EntityRecord, ExtractionReport]:
    """Read one record out of a row of named values.

    ``field_map`` names the columns a caller already knows, which is how a
    workbook with headers nobody would guess is read without a special case here.
    An explicit mapping wins over the built-in aliases, so a column that is
    labelled wrongly can be read correctly.
    """
    explicit = dict(field_map or {})
    by_column = {column: field for field, column in explicit.items()}
    values: dict[str, str] = {}
    cells: dict[str, object] = {}
    warnings: list[str] = []
    unmapped: list[str] = []
    seen_column_for: dict[str, str] = {}

    inferred: list[str] = []
    for column, cell in row.items():
        field, by_resemblance = _field_of_header(column, by_column)
        if field is None:
            unmapped.append(str(column))
            continue
        if by_resemblance:
            warnings.append(
                _coded(
                    "inferred_column",
                    f"{_payload_safe(str(column))}={_payload_safe(field)}",
                    f"column {str(column)!r} was read as {field} by its resemblance to a "
                    f"known label; it is not one of the names the reader knows",
                )
            )
            inferred.append(str(column))
        text = _text(cell)
        if not text:
            continue
        if field in values:
            warnings.append(
                _coded(
                    "duplicate_field",
                    f"{_payload_safe(field)}={_payload_safe(seen_column_for[field])},"
                    f"{_payload_safe(str(column))}",
                    f"two columns claim {field}: {seen_column_for[field]!r} and "
                    f"{column!r}; the first was used",
                )
            )
            continue
        values[field] = text
        cells[field] = cell
        seen_column_for[field] = str(column)

    currency = values.get("currency", "").strip().upper()
    if currency and currency not in CURRENCIES:
        warnings.append(
            _coded(
                "unknown_currency",
                _payload_safe(currency),
                f"unknown currency {currency!r}; it was dropped",
            )
        )
        currency = ""
    amount, currency, from_float, amount_warnings = _amount(
        cells.get("amount"), currency, seen_column_for.get("amount", "amount")
    )
    warnings.extend(amount_warnings)

    identifiers: list[Identifier] = []
    for field_name, kind in _IDENTIFIER_FIELDS:
        raw = values.get(field_name, "")
        if not raw:
            continue
        try:
            identifiers.append(Identifier(kind=kind, raw=raw))
        except OmniValueError:
            warnings.append(
                _coded(
                    "field_not_number",
                    f"{_payload_safe(field_name)}={_payload_safe(raw)}",
                    f"{field_name} {raw!r} holds no comparable number; it was ignored",
                )
            )

    alias = values.get("alias", "")
    record = EntityRecord(
        record_id=record_id or f"{source.kind.value}:{source.uri}#{source.location}",
        source=source,
        name=values.get("name", ""),
        aliases=(alias,) if alias else (),
        identifiers=tuple(identifiers),
        address=values.get("address", ""),
        phone=values.get("phone", ""),
        email=values.get("email", ""),
        amount=amount,
        currency=currency,
        raw=tuple((str(key), _text(value)) for key, value in row.items()),
    )
    found = tuple(sorted(set(values) | ({"amount"} if amount is not None else set())))
    missing = tuple(name for name in _REQUIRED if name not in values)
    report = ExtractionReport(
        source=source,
        record_id=record.record_id,
        found=found,
        missing=missing,
        unmapped_columns=tuple(unmapped),
        warnings=tuple(warnings),
        amount_from_float=from_float,
        inferred=tuple(inferred),
    )
    return record, report


def from_excel_row(
    row: Mapping[str, object],
    *,
    sheet: str,
    row_number: int,
    uri: str,
    sha256: str = "",
    record_id: str = "",
    field_map: Mapping[str, str] | None = None,
) -> tuple[EntityRecord, ExtractionReport]:
    """Read one row of a worksheet, with the sheet and the row as its location."""
    source = SourceStamp(
        kind=SourceKind.EXCEL,
        uri=uri,
        location=f"{sheet}!row {row_number}",
        sha256=sha256,
    )
    return from_mapping(row, source=source, record_id=record_id, field_map=field_map)


def from_database_row(
    row: Mapping[str, object],
    *,
    uri: str,
    table: str,
    key: str,
    sha256: str = "",
    record_id: str = "",
    field_map: Mapping[str, str] | None = None,
) -> tuple[EntityRecord, ExtractionReport]:
    """Read one row a cursor returned, with the table and the row key as its location."""
    source = SourceStamp(
        kind=SourceKind.DATABASE,
        uri=uri,
        location=f"{table}[{key}]",
        sha256=sha256,
    )
    return from_mapping(row, source=source, record_id=record_id, field_map=field_map)


def _lines(text: str) -> list[str]:
    """The non-empty lines of extracted text, without direction marks."""
    out: list[str] = []
    for line in text.splitlines():
        cleaned = _INVISIBLE.sub("", line).strip()
        if cleaned:
            out.append(cleaned)
    return out


def _split_label(line: str) -> tuple[str, str] | None:
    """Split a line into a label and a value, with or without a separator.

    Three shapes are read, in this order: ``label: value``, ``label    value``
    (the two-column header a PDF extractor leaves behind), and a known label
    followed by a space and its value (``الهاتف 0100 123 4567``). The longest
    label wins, so «رقم الملف الضريبي» is not read as «الملف الضريبي».
    """
    match = _LABEL_LINE.match(line)
    if match is not None:
        return match.group("label").strip(), match.group("value").strip()
    parts = _WIDE_GAP.split(line, maxsplit=1)
    if len(parts) > 1:
        return parts[0].strip(), parts[1].strip()
    folded = _folded(line)
    if folded in _ALIAS_TO_FIELD:
        return line.strip(), ""
    for alias, _name in _ALIASES_LONGEST_FIRST:
        if folded.startswith(f"{alias} "):
            words = line.split()
            # Only as many leading words as the longest alias could ever span. Trying
            # every word count rebuilt a line of thousands of words each time, which
            # turned one long line into quadratic work and hung the reader.
            limit = min(len(words) - 1, _MAX_ALIAS_WORDS)
            for count in range(limit, 0, -1):
                if _folded(" ".join(words[:count])) == alias:
                    return " ".join(words[:count]), " ".join(words[count:])
            return None
    return None


def _field_of_label(label: str) -> str | None:
    """The record field a printed label names, if it names one."""
    folded = _folded(label)
    direct = _ALIAS_TO_FIELD.get(folded)
    if direct is not None:
        return direct
    for alias, name in _ALIASES_LONGEST_FIRST:
        if folded.startswith(alias) and len(folded) - len(alias) <= 1:
            return name
    return _field_by_resemblance(folded)


def from_pdf_text(
    text: str,
    *,
    uri: str,
    page: str = "",
    sha256: str = "",
    record_id: str = "",
    field_map: Mapping[str, str] | None = None,
) -> tuple[EntityRecord, ExtractionReport]:
    """Read one entity out of the text ``omni.extract`` produced for a document.

    A label may be followed by its value on the same line, after a colon, a
    full-width colon, an equals sign or two spaces, or printed on the line below,
    which is what a two-column invoice header looks like after extraction. A line
    that names no known field is counted, not guessed at. ``field_map`` maps a
    printed label to a field name when the label is one the aliases do not know.
    """
    labels = dict(field_map or {})
    values: dict[str, str] = {}
    warnings: list[str] = []
    unmatched = 0
    pending: str | None = None

    for line in _lines(text):
        split = _split_label(line)
        field_name: str | None = None
        value = ""
        if split is not None:
            label, value = split
            field_name = labels.get(label) or _field_of_label(label)
        if field_name is None:
            if pending is not None and split is None:
                values[pending] = line
                pending = None
                continue
            unmatched += 1
            continue
        if not value:
            pending = field_name
            continue
        if field_name in values:
            warnings.append(
                _coded(
                    "label_twice",
                    _payload_safe(field_name),
                    f"the label for {field_name} is printed twice; the first was used",
                )
            )
            continue
        values[field_name] = value
        pending = None

    source = SourceStamp(
        kind=SourceKind.PDF,
        uri=uri,
        location=f"page {page}" if page else "text",
        sha256=sha256,
    )
    if unmatched:
        warnings.append(
            _coded(
                "lines_unread",
                str(unmatched),
                f"{unmatched} line(s) named no known field and were not read",
            )
        )
    read_by_shape, inferred, shape_warnings = _infer_from_text(text, values)
    values.update(read_by_shape)
    warnings.extend(shape_warnings)
    return _build(values, source, record_id, warnings, inferred)


def _build(
    values: Mapping[str, str],
    source: SourceStamp,
    record_id: str,
    warnings: list[str],
    inferred: tuple[str, ...] = (),
) -> tuple[EntityRecord, ExtractionReport]:
    """Assemble the record from already-mapped values."""
    identifiers: list[Identifier] = []
    for field_name, kind in _IDENTIFIER_FIELDS:
        raw = values.get(field_name, "")
        if not raw:
            continue
        try:
            identifiers.append(Identifier(kind=kind, raw=raw))
        except OmniValueError:
            warnings.append(
                _coded(
                    "field_not_number",
                    f"{_payload_safe(field_name)}={_payload_safe(raw)}",
                    f"{field_name} {raw!r} holds no comparable number; it was ignored",
                )
            )
    currency = values.get("currency", "").strip().upper()
    if currency and currency not in CURRENCIES:
        warnings.append(
            _coded(
                "unknown_currency",
                _payload_safe(currency),
                f"unknown currency {currency!r}; it was dropped",
            )
        )
        currency = ""
    amount, currency, from_float, amount_warnings = _amount(values.get("amount"), currency)
    warnings.extend(amount_warnings)
    alias = values.get("alias", "")
    record = EntityRecord(
        record_id=record_id or f"{source.kind.value}:{source.uri}#{source.location}",
        source=source,
        name=values.get("name", ""),
        aliases=(alias,) if alias else (),
        identifiers=tuple(identifiers),
        address=values.get("address", ""),
        phone=values.get("phone", ""),
        email=values.get("email", ""),
        amount=amount,
        currency=currency,
        raw=tuple(sorted(values.items())),
    )
    found = tuple(sorted(values))
    missing = tuple(name for name in _REQUIRED if name not in values)
    report = ExtractionReport(
        source=source,
        record_id=record.record_id,
        found=found,
        missing=missing,
        unmapped_columns=(),
        warnings=tuple(warnings),
        amount_from_float=from_float,
        inferred=tuple(inferred),
    )
    return record, report
