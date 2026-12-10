"""Reading a database server in bounded batches, with the engine's own refusal.

SQLite can be opened `mode=ro`. A server cannot, so a server connector is
read-only in three layers and only the last one is evidence:

1. the statement allowlist refuses anything that is not one read statement;
2. the session is put into the engine's read-only mode where the engine has one,
   and the mode is read back from the engine;
3. :meth:`DbapiConnector.read_only_proof` runs real write statements and records
   what the engine answered, and classifies the answer: a statement that failed
   for an unrelated reason (a missing column, a foreign key) is *not* proof of
   read-only and is recorded as such.

Reading streams through ``fetchmany``, so a table of millions of rows costs one
batch of memory. Every value is coerced to the typed value model: a numeric or
money column becomes :class:`decimal.Decimal` and is held in an Arrow decimal
column, so no amount ever passes through a binary float.
"""

from __future__ import annotations

import contextlib
import importlib
import ipaddress
import json
import re
import time
import uuid
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from datetime import time as clock_time
from decimal import Decimal, InvalidOperation
from enum import StrEnum
from typing import Any, Final

import pyarrow as pa

from omni.connectors.base import (
    ColumnInfo,
    ConnectorError,
    PushdownReport,
    ReadOnlyProof,
    TableInfo,
    WriteAttempt,
)
from omni.connectors.licensing import DatabaseImportGuard, current_guard
from omni.connectors.profiles import ConnectionProfile
from omni.connectors.secrets import SecretStore, resolve_secret

#: A decimal128 column carries at most this many digits.
DECIMAL128_PRECISION: Final[int] = 38
#: A decimal256 column carries at most this many digits.
DECIMAL256_PRECISION: Final[int] = 76
#: The shape given to an undeclared decimal column that held no value at all in its
#: first batch. A shape has to be chosen there: the batch still has to carry a
#: decimal type, and a narrower guess (``DECIMAL(1,0)``, the shape of no digits)
#: would refuse the first real value that arrived afterwards.
DEFAULT_DECIMAL_SHAPE: Final[tuple[int, int]] = (38, 10)
#: What one fetch asks the cursor for when the caller does not say.
DEFAULT_BATCH_SIZE: Final[int] = 50_000
#: The only statement heads a read connector accepts.
READ_HEAD_WORDS: Final[frozenset[str]] = frozenset({"select", "with", "explain"})
#: Alias given to the wrapped query when a count is taken.
COUNT_ALIAS: Final[str] = "omni_count"
#: A quoted identifier names a table, or a schema and a table.
MAX_IDENTIFIER_PARTS: Final[int] = 2
#: The number of seconds in a day, the bound of a time-of-day value.
SECONDS_PER_DAY: Final[int] = 86_400
#: A decimal declaration carries a precision and a scale: ``DECIMAL(18,2)``.
DECIMAL_ARG_COUNT: Final[int] = 2
#: The DB-API description tuple positions of precision and scale.
DESCRIPTION_PRECISION: Final[int] = 4
DESCRIPTION_SCALE: Final[int] = 5
DECLARED_RE: Final[re.Pattern[str]] = re.compile(
    r"^(?P<base>[A-Z0-9_ ]*?)\s*\((?P<args>[^)]*)\)\s*(?P<tail>[A-Z0-9_ ]*)$"
)


class DriverUnavailableError(ConnectorError):
    """Raised when the driver package an engine needs is not installed."""

    def __init__(self, engine: str, modules: Sequence[str], install: str) -> None:
        """Say, in Arabic, which package is missing and the command that installs it."""
        super().__init__(
            f"سائق {engine} غير مثبّت على هذا الجهاز. ثبّته بالأمر: {install}",
            code="OMNI-CON-030",
            context={"engine": engine, "modules": list(modules), "install": install},
        )
        self.engine = engine
        self.modules = tuple(modules)
        self.install = install


class ConnectionFailedError(ConnectorError):
    """Raised when the server refused the connection."""

    def __init__(self, engine: str, target: str, reason: str) -> None:
        """Carry the reason the driver gave, without the credential."""
        super().__init__(
            f"تعذّر الاتصال بقاعدة {engine} على {target}. راجع الخادم والمنفذ وبيانات الدخول. "
            f"السبب من السائق: {reason}",
            code="OMNI-CON-031",
            context={"engine": engine, "target": target, "reason": reason},
        )


class QueryFailedError(ConnectorError):
    """Raised when the server refused a read statement."""

    def __init__(self, engine: str, reason: str, *, query: str = "") -> None:
        """Carry the engine's own message and the head of the statement."""
        super().__init__(
            f"the {engine} server refused the read statement: {reason}",
            code="OMNI-CON-032",
            context={"engine": engine, "reason": reason, "query": query[:200]},
        )


class DecimalPrecisionError(ConnectorError):
    """Raised when a value would lose digits to fit its column."""

    def __init__(
        self, column: str, value: str, *, precision: int | None, scale: int | None, engine: str
    ) -> None:
        """Name the column, the value and the shape it does not fit."""
        shape = f"DECIMAL({precision},{scale})" if precision is not None else "an exact decimal"
        super().__init__(
            f"العمود «{column}» يحمل قيمة عشرية لا تنسجم مع {shape} بلا فقد أرقام: {value}. "
            f"اضبط نوع العمود صراحة في الاستعلام، مثل CAST({column} AS DECIMAL(38,6)).",
            code="OMNI-CON-033",
            context={
                "engine": engine,
                "column": column,
                "value": value,
                "precision": precision,
                "scale": scale,
            },
        )


class ValueCoercionError(ConnectorError):
    """Raised when a driver returned a value the typed model cannot hold."""

    def __init__(self, column: str, engine: str, reason: str, value_type: str) -> None:
        """Name the column, the engine and the Python type that arrived."""
        super().__init__(
            f"the {engine} driver returned a {value_type} for column '{column}', which {reason}",
            code="OMNI-CON-034",
            context={"engine": engine, "column": column, "type": value_type},
        )


@dataclass(frozen=True, slots=True)
class DriverSpec:
    """The DB-API facts a connector needs before it has a driver in hand."""

    engine: str
    modules: tuple[str, ...]
    install: str
    paramstyle: str
    quote: str = '"'

    def placeholder(self, index: int) -> str:
        """The placeholder for parameter ``index`` (zero based) in this driver's style."""
        if self.paramstyle == "qmark":
            return "?"
        if self.paramstyle in {"numeric", "named"}:
            return f":{index + 1}"
        # 'format' and 'pyformat' both accept positional %s.
        return "%s"

    def placeholders(self, count: int) -> str:
        """A comma separated list of ``count`` placeholders."""
        if count <= 0:
            raise ConnectorError(
                "a parameter list must hold at least one value",
                code="OMNI-CON-035",
                context={"count": count},
            )
        return ", ".join(self.placeholder(index) for index in range(count))


#: The taxonomy code of a result that names two columns the same way.
REPEATED_COLUMN_CODE: Final[str] = "OMNI-CON-066"


def refuse_repeated_column_names(names: Sequence[str]) -> None:
    """Refuse a result that names two columns the same way.

    Measured ١٠ ديسمبر ٢٠٢٦: a query over a join returns ``id, amount, amount``, the
    write succeeds, and the step that turns the batch into a mapping keeps only the
    last ``amount`` - the first column's money is gone and nothing said so. The
    connector hands out the batch, so the connector refuses it here, naming the
    columns and telling the user how to alias them. Renaming them here was tried
    and rejected: it silently changes the names the user wrote.
    """
    repeated = sorted({name for name in names if list(names).count(name) > 1})
    if not repeated:
        return
    example = ", ".join(f"{name} AS {name}_1, {name} AS {name}_2" for name in repeated)
    raise ConnectorError(
        "الاستعلام بيرجّع عمودين أو أكتر بنفس الاسم: "
        + "، ".join(f"«{name}»" for name in repeated)
        + ". النتيجة بتتحوّل لجدول، والجدول مش بيقبل عمودين بنفس الاسم — واحد منهم بيضيع. "
        f"سمّي كل واحد باسم مختلف في الاستعلام نفسه، زي: SELECT {example}",
        code=REPEATED_COLUMN_CODE,
        context={
            "duplicate_columns": repeated,
            "columns": list(names),
            "suggestion": [f"{name} AS {name}_1" for name in repeated],
        },
    )


def quote_identifier(name: str, quote: str = '"') -> str:
    """Quote one identifier (or ``schema.table``) for the engine.

    A quoted identifier is the only thing this connector ever puts into SQL from
    outside: table and column names chosen from the catalogue. The quote
    character is doubled, control characters are refused, and nothing else is
    escaped because nothing else is interpolated.
    """
    parts = [part.strip() for part in str(name).split(".")]
    if not 1 <= len(parts) <= MAX_IDENTIFIER_PARTS:
        raise ConnectorError(
            "an identifier names a table or a schema and a table, nothing longer",
            code="OMNI-CON-036",
            context={"identifier": name},
        )
    rendered: list[str] = []
    for part in parts:
        if not part:
            raise ConnectorError(
                "an identifier is empty",
                code="OMNI-CON-036",
                context={"identifier": name},
            )
        if any(character in part for character in ("\x00", "\n", "\r")):
            raise ConnectorError(
                "an identifier holds a control character",
                code="OMNI-CON-036",
                context={"identifier": name},
            )
        rendered.append(f"{quote}{part.replace(quote, quote * 2)}{quote}")
    return ".".join(rendered)


class LogicalKind(StrEnum):
    """What a column holds, once the engine's own type name is put aside."""

    BOOLEAN = "boolean"
    INTEGER = "integer"
    DECIMAL = "decimal"
    FLOAT = "float"
    TEXT = "text"
    DATE = "date"
    TIME = "time"
    DURATION = "duration"
    TIMESTAMP = "timestamp"
    TIMESTAMP_TZ = "timestamp_tz"
    BINARY = "binary"
    JSON = "json"
    NULL = "null"


@dataclass(frozen=True, slots=True)
class LogicalType:
    """One column's Arrow type, and the decimal shape when it is exact."""

    kind: LogicalKind
    precision: int | None = None
    scale: int | None = None

    def arrow(self) -> pa.DataType:
        """The Arrow type this logical type is stored as."""
        if self.kind is LogicalKind.DECIMAL:
            precision, scale = self.decimal_shape()
            if precision <= DECIMAL128_PRECISION:
                return pa.decimal128(precision, scale)
            return pa.decimal256(precision, scale)
        return ARROW_TYPES[self.kind]

    def decimal_shape(self) -> tuple[int, int]:
        """The (precision, scale) of a decimal column, or a typed error if unknown."""
        if self.precision is None or self.scale is None:
            raise ConnectorError(
                "a decimal column must have its precision and scale resolved before a batch "
                "is built",
                code="OMNI-CON-037",
                context={"kind": str(self.kind)},
            )
        return self.precision, self.scale

    def to_dict(self) -> dict[str, Any]:
        """Serialise for a report."""
        return {"kind": str(self.kind), "precision": self.precision, "scale": self.scale}


#: The Arrow type each kind is stored as, except a decimal, which carries its shape.
ARROW_TYPES: Final[dict[LogicalKind, pa.DataType]] = {
    LogicalKind.BOOLEAN: pa.bool_(),
    LogicalKind.INTEGER: pa.int64(),
    LogicalKind.FLOAT: pa.float64(),
    LogicalKind.TEXT: pa.string(),
    LogicalKind.JSON: pa.string(),
    LogicalKind.DATE: pa.date32(),
    LogicalKind.TIME: pa.time64("us"),
    LogicalKind.DURATION: pa.duration("us"),
    LogicalKind.TIMESTAMP: pa.timestamp("us"),
    LogicalKind.TIMESTAMP_TZ: pa.timestamp("us", tz="UTC"),
    LogicalKind.BINARY: pa.binary(),
    LogicalKind.NULL: pa.null(),
}


@dataclass(frozen=True, slots=True)
class DeclaredType:
    """A type name split into its base and its integer arguments."""

    base: str
    args: tuple[int, ...] = ()


def parse_declared(name: str) -> DeclaredType:
    """Read ``NUMERIC(18,2)``, ``TIMESTAMP(6) WITH TIME ZONE`` and friends."""
    text = " ".join(str(name).replace("`", " ").split()).upper()
    args: list[int] = []
    match = DECLARED_RE.match(text)
    if match:
        base = match.group("base").strip()
        tail = match.group("tail").strip()
        text = f"{base} {tail}".strip()
        for piece in match.group("args").replace(" ", "").split(","):
            if piece.isdigit():
                args.append(int(piece))
    for suffix in (" UNSIGNED", " ZEROFILL", " SIGNED"):
        text = text.replace(suffix, "")
    return DeclaredType(base=" ".join(text.split()), args=tuple(args))


@dataclass(frozen=True, slots=True)
class ColumnMeta:
    """What the cursor or the catalogue says about one column, before values arrive."""

    name: str
    type_name: str = ""
    precision: int | None = None
    scale: int | None = None


#: Python types a driver returns, and the kind each one means. ``bool`` is looked at
#: before ``int`` because every bool is an int, and ``datetime`` before ``date``.
VALUE_KINDS: Final[tuple[tuple[type, LogicalKind], ...]] = (
    (bool, LogicalKind.BOOLEAN),
    (int, LogicalKind.INTEGER),
    (Decimal, LogicalKind.DECIMAL),
    (float, LogicalKind.FLOAT),
    (date, LogicalKind.DATE),
    (clock_time, LogicalKind.TIME),
    (timedelta, LogicalKind.DURATION),
    (bytes, LogicalKind.BINARY),
    (bytearray, LogicalKind.BINARY),
    (memoryview, LogicalKind.BINARY),
    (str, LogicalKind.TEXT),
    (dict, LogicalKind.JSON),
    (list, LogicalKind.JSON),
)


def infer_from_value(value: object) -> LogicalType | None:
    """Guess a column's kind from one value, when the source named no usable type."""
    if isinstance(value, datetime):
        return LogicalType(
            LogicalKind.TIMESTAMP_TZ if value.tzinfo is not None else LogicalKind.TIMESTAMP
        )
    if value is None:
        return None
    for python_type, kind in VALUE_KINDS:
        if isinstance(value, python_type):
            return LogicalType(kind)
    return LogicalType(LogicalKind.TEXT)


@dataclass(frozen=True, slots=True)
class TypeMap:
    """One engine's type names, resolved to the typed value model."""

    engine: str
    rules: Mapping[str, LogicalType]
    default: LogicalType = LogicalType(LogicalKind.TEXT)
    override: Callable[[DeclaredType], LogicalType | None] | None = None

    def resolve(self, meta: ColumnMeta) -> LogicalType:
        """Resolve one column from its declared type, keeping exact decimal shapes."""
        if not str(meta.type_name).strip() and meta.precision is None:
            # The driver named no type: let the first value decide, and a column
            # that is null all the way through stays a null column.
            return LogicalType(LogicalKind.NULL)
        declared = parse_declared(meta.type_name)
        if self.override is not None:
            special = self.override(declared)
            if special is not None:
                return special
        rule = self.rules.get(declared.base)
        if rule is None:
            rule = self.rules.get(meta.type_name.upper().strip())
        if rule is not None:
            if rule.kind is not LogicalKind.DECIMAL:
                return rule
            return self._decimal(rule, declared, meta)
        if meta.precision is not None:
            return self._decimal(LogicalType(LogicalKind.DECIMAL), declared, meta)
        return self.default

    def _decimal(self, rule: LogicalType, declared: DeclaredType, meta: ColumnMeta) -> LogicalType:
        """Combine the rule's default shape with the declared and cursor-reported one."""
        scale = rule.scale
        if len(declared.args) >= DECIMAL_ARG_COUNT:
            scale = declared.args[1]
        elif meta.scale is not None:
            scale = meta.scale
        precision = rule.precision
        if declared.args:
            precision = declared.args[0]
        elif meta.precision is not None:
            precision = meta.precision
        if precision is not None and scale is not None and scale > precision:
            scale = precision
        return LogicalType(LogicalKind.DECIMAL, precision, scale)


@dataclass(frozen=True, slots=True)
class IntrospectRequest:
    """What the caller wants the catalogue read for."""

    schema: str | None = None
    count_rows: bool = False


#: ``(connection, request) -> tables``
Introspector = Callable[[Any, IntrospectRequest], tuple[TableInfo, ...]]
#: ``(profile, driver, password) -> connection``
ConnectFactory = Callable[[ConnectionProfile, Any, "str | None"], Any]
#: ``(connection) -> guard names that were applied and read back``
Guard = Callable[[Any], tuple[str, ...]]
#: ``(table, column, kind) -> ((statement, kind), ...)``
ProbeBuilder = Callable[[str, str, LogicalKind], tuple[tuple[str, str], ...]]
#: ``(error) -> reason when the engine refused because the session is read-only``
Refusal = Callable[[BaseException], str | None]
#: ``(connection, query) -> plan lines``
Explainer = Callable[[Any, str, "Sequence[object] | None"], tuple[str, ...]]
#: ``(connection, batch_size, driver) -> cursor``
CursorOpener = Callable[[Any, int, Any], Any]


@dataclass(frozen=True, slots=True)
class Dialect:
    """Everything one engine does differently, in one object."""

    engine: str
    spec: DriverSpec
    types: TypeMap
    connect: ConnectFactory
    guard: Guard
    introspect: Introspector
    probes: ProbeBuilder
    refusal: Refusal
    explain: Explainer
    open_cursor: CursorOpener
    rearm: Callable[[Any], None] | None = None
    health_query: str = "SELECT 1"
    guard_note: str = ""
    #: How this engine spells a row limit. PostgreSQL and Oracle take a trailing
    #: ``FETCH FIRST``, MySQL a trailing ``LIMIT``, and SQL Server a ``TOP`` between
    #: ``SELECT`` and the projection; a statement built with another engine's
    #: spelling is a syntax error, not a limit.
    limit_prefix: str = ""
    limit_suffix: str = "FETCH FIRST {count} ROWS ONLY"


def import_driver(spec: DriverSpec) -> Any:
    """Import the first driver package of ``spec`` that is installed."""
    for module_name in spec.modules:
        try:
            return importlib.import_module(module_name)
        except ImportError:
            continue
    raise DriverUnavailableError(spec.engine, spec.modules, spec.install)


def connect_timeout(profile: ConnectionProfile, default: int) -> int:
    """The connect timeout the profile asks for, as a whole number of seconds.

    The option arrives from a form field, so a typo there is a value the user can
    fix, not a ``ValueError`` from the middle of a driver call.
    """
    raw = str(profile.options.get("connect_timeout", default)).strip()
    if not raw:
        return default
    try:
        seconds = int(float(raw))
    except (TypeError, ValueError) as exc:
        raise ConnectorError(
            "the connect_timeout option is not a number of seconds",
            code="OMNI-CON-044",
            context={"connect_timeout": raw, "engine": profile.engine},
        ) from exc
    if seconds < 0:
        raise ConnectorError(
            "the connect_timeout option cannot be negative",
            code="OMNI-CON-044",
            context={"connect_timeout": raw, "engine": profile.engine},
        )
    return seconds


def decimal_shape(value: Decimal) -> tuple[int, int]:
    """The (integer digits, scale) a value needs, ignoring leading zeros."""
    _sign, digits, exponent = value.as_tuple()
    if not isinstance(exponent, int):  # NaN or infinity
        raise InvalidOperation("a non-finite decimal has no shape")
    scale = max(0, -exponent)
    integer_digits = max(0, len(digits) + min(0, exponent))
    trimmed = 0
    for digit in digits[: max(0, len(digits) - scale)]:
        if digit:
            break
        trimmed += 1
    return max(0, integer_digits - trimmed), scale


def fit_decimal(values: Sequence[object], *, column: str, engine: str) -> LogicalType:
    """Choose the smallest exact decimal shape that holds every value in a batch."""
    scale = 0
    integer_digits = 0
    seen = False
    for value in values:
        if value is None:
            continue
        if isinstance(value, bool) or not isinstance(value, (Decimal, int)):
            raise ValueCoercionError(
                column, engine, "cannot be held in an exact decimal column", type(value).__name__
            )
        number = value if isinstance(value, Decimal) else Decimal(value)
        try:
            whole, places = decimal_shape(number)
        except InvalidOperation as exc:
            raise ValueCoercionError(
                column, engine, "is not a finite decimal", type(value).__name__
            ) from exc
        seen = True
        scale = max(scale, places)
        integer_digits = max(integer_digits, whole)
    if not seen:
        # Nothing to shape it from. A ``DECIMAL(1,0)`` here would be pinned as the
        # column's type and refuse the first real value that arrived in a later
        # batch, so the widest decimal128 shape is used instead.
        return LogicalType(LogicalKind.DECIMAL, *DEFAULT_DECIMAL_SHAPE)
    precision = max(1, integer_digits + scale)
    if precision > DECIMAL256_PRECISION:
        raise DecimalPrecisionError(
            column,
            "the batch holds a value wider than 76 digits",
            precision=None,
            scale=scale,
            engine=engine,
        )
    return LogicalType(LogicalKind.DECIMAL, precision, scale)


def _coerce_decimal(
    value: object,
    logical: LogicalType,
    *,
    column: str,
    engine: str,
    allow_float: bool,
) -> Decimal:
    """Turn one driver value into an exact Decimal, or refuse it."""
    if isinstance(value, Decimal):
        number = value
    elif isinstance(value, bool):
        raise ValueCoercionError(
            column, engine, "is a boolean where an exact decimal was declared", "bool"
        )
    elif isinstance(value, int):
        number = Decimal(value)
    elif isinstance(value, str):
        number = _read_decimal_text(value, column=column, engine=engine)
    elif isinstance(value, float):
        if not allow_float:
            raise ValueCoercionError(
                column,
                engine,
                "arrived as a binary float, whose digits cannot be recovered exactly; cast the "
                "column in the query or enable allow_float_decimal deliberately",
                "float",
            )
        number = Decimal(str(value))
    else:
        raise ValueCoercionError(
            column, engine, "cannot be held in an exact decimal column", type(value).__name__
        )
    precision, scale = logical.decimal_shape()
    try:
        whole, places = decimal_shape(number)
    except InvalidOperation as exc:
        raise ValueCoercionError(
            column, engine, "is not a finite decimal", type(value).__name__
        ) from exc
    if places > scale or whole + scale > precision:
        raise DecimalPrecisionError(
            column, str(number), precision=precision, scale=scale, engine=engine
        )
    return number


def _read_decimal_text(value: str, *, column: str, engine: str) -> Decimal:
    """Read a decimal the driver sent as text, including an engine's money format.

    A plain decimal is read as it is. A currency amount is not a plain decimal:
    PostgreSQL's ``money`` column arrives as text in the server's own money locale
    (``$1,234.56``, ``1.234,56 €``), so it is read by the one rule that holds in
    every locale: money always prints exactly two fraction digits, so the last
    separator followed by exactly two digits is the decimal mark and every other
    separator is grouping. A string that fits neither reading is refused, never
    guessed at.
    """
    text = value.strip()
    try:
        return Decimal(text)
    except InvalidOperation:
        pass
    money = _read_money_text(text)
    if money is None:
        raise ValueCoercionError(
            column, engine, "is not a number the decimal model can read", "str"
        )
    return money


#: The fraction digits a currency format always prints.
MONEY_FRACTION_DIGITS: Final[int] = 2


def _read_money_text(text: str) -> Decimal | None:
    """Read a currency-formatted amount, or return ``None`` when it is not one."""
    raw = text.strip()
    if not raw:
        return None
    negative = (
        (raw.startswith("(") and raw.endswith(")")) or raw.startswith("-") or raw.endswith("-")
    )
    body = raw.strip("()").rstrip("-").lstrip("-")
    # Keep only digits and separators: a currency symbol, a space or a letter next
    # to the amount says nothing about where the decimal mark is.
    body = "".join(character for character in body if character.isdigit() or character in ".,")
    mark = max(body.rfind("."), body.rfind(","))
    if mark < 0:
        digits = "".join(character for character in body if character.isdigit())
        if not digits or any(character.isalpha() for character in body):
            return None
        whole, fraction = digits, ""
    else:
        fraction = body[mark + 1 :]
        if not fraction.isdigit() or len(fraction) != MONEY_FRACTION_DIGITS:
            # No decimal mark of the money shape: every separator is grouping.
            digits = "".join(character for character in body if character.isdigit())
            if not digits:
                return None
            whole, fraction = digits, ""
        else:
            whole = "".join(character for character in body[:mark] if character.isdigit())
            if not whole:
                whole = "0"
    if any(character.isalpha() and character not in "\xa0" for character in body):
        # A currency symbol is expected; a word is not an amount.
        return None
    try:
        number = Decimal(f"{whole}.{fraction}" if fraction else whole)
    except InvalidOperation:
        return None
    return -number if negative and number > 0 else number


def _range_text(value: object) -> str | None:
    """Render a driver's range object in PostgreSQL's own range spelling."""
    lower = getattr(value, "lower", None)
    upper = getattr(value, "upper", None)
    bounds = getattr(value, "bounds", None)
    is_empty = getattr(value, "isempty", None)
    if bounds is None or is_empty is None:
        return None
    if is_empty:
        return "empty"
    opening = "[" if str(bounds).startswith("[") else "("
    closing = "]" if str(bounds).endswith("]") else ")"
    return f"{opening}{'' if lower is None else lower},{'' if upper is None else upper}{closing}"


def coerce_value(
    value: object,
    logical: LogicalType,
    *,
    column: str,
    engine: str,
    allow_float_decimal: bool = False,
) -> object:
    """Turn one driver value into the Python value its Arrow type expects."""
    if value is None:
        return None
    handler = COERCERS.get(logical.kind)
    if handler is None:
        return value
    return handler(value, logical, column=column, engine=engine, allow_float=allow_float_decimal)


def _coerce_boolean(
    value: object, _logical: LogicalType, *, column: str, engine: str, allow_float: bool = False
) -> object:
    """Read a boolean from the shapes drivers use for one."""
    del allow_float
    if isinstance(value, bool):
        return value
    if isinstance(value, int) and value in (0, 1):
        return bool(value)
    if isinstance(value, str) and value.strip().lower() in {"0", "1", "t", "f", "true", "false"}:
        return value.strip().lower() in {"1", "t", "true"}
    raise ValueCoercionError(column, engine, "is not a boolean", type(value).__name__)


def _coerce_integer(
    value: object, _logical: LogicalType, *, column: str, engine: str, allow_float: bool = False
) -> object:
    """Read an integer, refusing a fractional value rather than truncating it."""
    del allow_float
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, int):
        return value
    if isinstance(value, Decimal) and value == value.to_integral_value():
        return int(value)
    if isinstance(value, str) and value.strip().lstrip("-").isdigit():
        return int(value.strip())
    raise ValueCoercionError(column, engine, "is not an integer", type(value).__name__)


def _coerce_float(
    value: object, _logical: LogicalType, *, column: str, engine: str, allow_float: bool = False
) -> object:
    """Read a binary float column, which is never a money column."""
    del allow_float
    if isinstance(value, (bool, int, float, Decimal)):
        return float(value)
    raise ValueCoercionError(column, engine, "is not a number", type(value).__name__)


#: The address objects a driver returns for inet, cidr and the interface types.
IP_TYPES: Final = (
    ipaddress.IPv4Address,
    ipaddress.IPv6Address,
    ipaddress.IPv4Network,
    ipaddress.IPv6Network,
    ipaddress.IPv4Interface,
    ipaddress.IPv6Interface,
)


def _text_of(value: object, logical: LogicalType, *, column: str, engine: str) -> str | None:
    """The text a driver value stands for, or ``None`` when it stands for none."""
    text: str | None = None
    if isinstance(value, str):
        text = value
    elif isinstance(value, (bytes, bytearray, memoryview)):
        try:
            text = bytes(value).decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ValueCoercionError(
                column, engine, "is not UTF-8 text", type(value).__name__
            ) from exc
    elif isinstance(value, uuid.UUID):
        # A driver returns a UUID object for a uuid column, and a uuid is text.
        text = str(value)
    elif isinstance(value, IP_TYPES):
        # inet, cidr and the interface types arrive as ipaddress objects.
        text = str(value)
    elif _range_text(value) is not None:
        text = _range_text(value)
    elif isinstance(value, (dict, list)) and logical.kind is LogicalKind.JSON:
        text = json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)
    elif isinstance(value, (list, tuple)) and logical.kind is LogicalKind.TEXT:
        # An array column: the exact text is the array's own JSON form, so no
        # element is flattened and no separator is invented.
        text = json.dumps(list(value), ensure_ascii=False, default=str)
    return text


def _coerce_text(
    value: object, logical: LogicalType, *, column: str, engine: str, allow_float: bool = False
) -> object:
    """Read text, decoding the driver's bytes and serialising a structured value."""
    del allow_float
    text = _text_of(value, logical, column=column, engine=engine)
    if text is None:
        raise ValueCoercionError(column, engine, "is not text", type(value).__name__)
    return text


def _coerce_date(
    value: object, _logical: LogicalType, *, column: str, engine: str, allow_float: bool = False
) -> object:
    """Read a calendar date, dropping the time when the driver adds one."""
    del allow_float
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        try:
            return date.fromisoformat(value.strip()[:10])
        except ValueError as exc:
            raise ValueCoercionError(column, engine, "is not an ISO date", "str") from exc
    raise ValueCoercionError(column, engine, "is not a date", type(value).__name__)


def _coerce_time(
    value: object, _logical: LogicalType, *, column: str, engine: str, allow_float: bool = False
) -> object:
    """Read a time of day from the clock value or the duration some drivers send."""
    del allow_float
    if isinstance(value, clock_time):
        return value
    if isinstance(value, timedelta):
        return _midnight_plus(value, column=column, engine=engine)
    raise ValueCoercionError(column, engine, "is not a time of day", type(value).__name__)


def _coerce_duration(
    value: object, _logical: LogicalType, *, column: str, engine: str, allow_float: bool = False
) -> object:
    """Read a duration, which MySQL's TIME and the interval types produce."""
    del allow_float
    if isinstance(value, timedelta):
        return value
    raise ValueCoercionError(column, engine, "is not a duration", type(value).__name__)


def _coerce_timestamp(
    value: object, _logical: LogicalType, *, column: str, engine: str, allow_float: bool = False
) -> object:
    """Read a wall-clock timestamp; an aware value is moved to UTC and kept exact."""
    del allow_float
    if isinstance(value, datetime):
        if value.tzinfo is None:
            return value
        return value.astimezone(UTC).replace(tzinfo=None)
    if isinstance(value, date):
        return datetime(value.year, value.month, value.day)  # noqa: DTZ001 - a date column
    if isinstance(value, str):
        try:
            return datetime.fromisoformat(value.strip())
        except ValueError as exc:
            raise ValueCoercionError(column, engine, "is not an ISO timestamp", "str") from exc
    raise ValueCoercionError(column, engine, "is not a timestamp", type(value).__name__)


def _coerce_timestamp_tz(
    value: object, _logical: LogicalType, *, column: str, engine: str, allow_float: bool = False
) -> object:
    """Read an instant; a naive value is refused because the instant would be a guess."""
    del allow_float
    if isinstance(value, datetime) and value.tzinfo is not None:
        return value.astimezone(UTC)
    raise ValueCoercionError(
        column,
        engine,
        "is a timestamp without a timezone in a column declared with one, so the instant is "
        "ambiguous; cast the column in the query",
        type(value).__name__,
    )


def _coerce_binary(
    value: object, _logical: LogicalType, *, column: str, engine: str, allow_float: bool = False
) -> object:
    """Read raw bytes."""
    del allow_float
    if isinstance(value, (bytes, bytearray, memoryview)):
        return bytes(value)
    raise ValueCoercionError(column, engine, "is not binary data", type(value).__name__)


def _coerce_decimal_kind(
    value: object, logical: LogicalType, *, column: str, engine: str, allow_float: bool = False
) -> object:
    """Read an exact decimal and check it fits the column without rounding."""
    return _coerce_decimal(value, logical, column=column, engine=engine, allow_float=allow_float)


#: The handler for each kind. A kind with no handler passes the value through.
COERCERS: Final[dict[LogicalKind, Callable[..., object]]] = {
    LogicalKind.BOOLEAN: _coerce_boolean,
    LogicalKind.INTEGER: _coerce_integer,
    LogicalKind.FLOAT: _coerce_float,
    LogicalKind.DECIMAL: _coerce_decimal_kind,
    LogicalKind.TEXT: _coerce_text,
    LogicalKind.JSON: _coerce_text,
    LogicalKind.DATE: _coerce_date,
    LogicalKind.TIME: _coerce_time,
    LogicalKind.DURATION: _coerce_duration,
    LogicalKind.TIMESTAMP: _coerce_timestamp,
    LogicalKind.TIMESTAMP_TZ: _coerce_timestamp_tz,
    LogicalKind.BINARY: _coerce_binary,
}


def _midnight_plus(value: timedelta, *, column: str, engine: str) -> clock_time:
    """Read a driver's timedelta as a time of day, refusing one that leaves the day."""
    seconds = value.total_seconds()
    if not 0 <= seconds < SECONDS_PER_DAY:
        raise ValueCoercionError(
            column, engine, "is a duration that does not fit in a time of day", "timedelta"
        )
    whole = int(seconds)
    return clock_time(whole // 3600, whole % 3600 // 60, whole % 60, value.microseconds)


@dataclass(slots=True)
class DbapiConnector:
    """Read one server database through a DB-API driver, in bounded batches."""

    profile: ConnectionProfile
    dialect: Dialect
    driver: Any = None
    secret_store: SecretStore | None = None
    batch_size: int = DEFAULT_BATCH_SIZE
    allow_float_decimal: bool = False
    licence_guard: DatabaseImportGuard | None = None
    name: str = field(default="", init=False)
    _connection: Any = field(default=None, init=False, repr=False)
    _driver: Any = field(default=None, init=False, repr=False)
    _guards: tuple[str, ...] = field(default=(), init=False)
    #: One column's type, pinned by its position in the statement that is being read
    #: so every batch of that statement agrees. Keyed by position, not by name: two
    #: columns of one result can share a name, and a name from an earlier statement
    #: says nothing about this one.
    _pinned: dict[int, LogicalType] = field(default_factory=dict, init=False, repr=False)

    def __post_init__(self) -> None:
        """Import the driver, open the connection and put the read-only guard on."""
        if self.dialect.engine != self.profile.engine:
            raise ConnectorError(
                "the connector and the profile name different engines",
                code="OMNI-CON-038",
                context={"connector": self.dialect.engine, "profile": self.profile.engine},
            )
        (self.licence_guard or current_guard()).require(self.dialect.engine)
        self._driver = self.driver if self.driver is not None else import_driver(self.dialect.spec)
        password = self._password()
        try:
            self._connection = self.dialect.connect(self.profile, self._driver, password)
        except ConnectorError:
            raise
        except Exception as error:  # the driver's own error type, deliberately broad
            raise ConnectionFailedError(
                self.dialect.engine, self.profile.describe(), _message(error)
            ) from error
        self.name = self.dialect.engine
        self._guards = self.dialect.guard(self._connection)

    # ---- lifecycle -----------------------------------------------------

    @property
    def connection(self) -> Any:
        """The open DB-API connection."""
        if self._connection is None:  # pragma: no cover - set in __post_init__
            raise ConnectorError("the connector is not open", code="OMNI-CON-039")
        return self._connection

    @property
    def guards(self) -> tuple[str, ...]:
        """The read-only guards that were applied and read back at open time."""
        return self._guards

    def close(self) -> None:
        """Close the connection, ignoring a driver that has already closed it."""
        if self._connection is not None:
            try:
                self._connection.close()
            finally:
                self._connection = None

    def __enter__(self) -> DbapiConnector:
        """Use the connector as a context manager."""
        return self

    def __exit__(self, *exc_info: object) -> None:
        """Close the connection on the way out."""
        self.close()

    # ---- statements ----------------------------------------------------

    def password(self) -> str:
        """The secret this profile points at, read from the encrypted store."""
        return resolve_secret(self.secret_store, self.profile.secret_ref)

    def _password(self) -> str | None:
        """The password for the driver, or ``None`` when the profile keeps none."""
        if not self.profile.secret_ref:
            return None
        return self.password()

    def placeholders(self, count: int) -> str:
        """The engine's placeholder list for a parameterised statement."""
        return self.dialect.spec.placeholders(count)

    def quote(self, identifier: str) -> str:
        """Quote a table or column name for this engine."""
        return quote_identifier(identifier, self.dialect.spec.quote)

    def _assert_select(self, query: str) -> str:
        """Refuse anything that is not a single read statement.

        This is the second line of defence. The first is the server itself: a
        read-only session, or a login that holds only read rights. The scan below
        refuses comments, a second statement and every word that writes or locks,
        looking only outside string literals and quoted names.
        """
        stripped = query.strip().rstrip(";")
        if ";" in _outside_quotes(stripped):
            raise ConnectorError(
                "only one statement may be sent at a time",
                code="OMNI-CON-016",
                context={"query": query[:200]},
            )
        first = stripped.split(None, 1)[0].lower() if stripped else ""
        if first not in READ_HEAD_WORDS:
            raise ConnectorError(
                "only read statements are accepted",
                code="OMNI-CON-017",
                context={"query": query[:200], "first_word": first},
            )
        refusal = _write_marker(stripped)
        if refusal:
            raise ConnectorError(
                "only read statements are accepted",
                code="OMNI-CON-017",
                context={"query": query[:200], "refused": refusal},
            )
        return stripped

    def _execute(self, cursor: Any, query: str, params: Sequence[object] | None) -> None:
        """Run one statement with its parameters, never with values in the text."""
        if params:
            cursor.execute(query, tuple(params))
        else:
            cursor.execute(query)

    def _cursor(self, batch_size: int | None = None) -> Any:
        """A cursor that streams instead of buffering the whole result."""
        size = self.batch_size if batch_size is None else batch_size
        if size <= 0:
            raise ConnectorError(
                "the batch size must be positive",
                code="OMNI-CON-018",
                context={"batch_size": size},
            )
        return self.dialect.open_cursor(self.connection, size, self._driver)

    def batches(
        self,
        query: str,
        *,
        batch_size: int | None = None,
        params: Sequence[object] | None = None,
    ) -> Iterator[pa.RecordBatch]:
        """Yield the result in bounded batches, never the whole result at once."""
        statement = self._assert_select(query)
        size = self.batch_size if batch_size is None else batch_size
        self._pinned.clear()
        cursor = self._cursor(size)
        try:
            self._execute(cursor, statement, params)
            description = list(getattr(cursor, "description", None) or ())
            if not description:
                return
            names = [str(entry[0]) for entry in description]
            refuse_repeated_column_names(names)
            logicals = [self.dialect.types.resolve(self._meta(entry)) for entry in description]
            while True:
                rows = cursor.fetchmany(size)
                if not rows:
                    break
                yield self._batch(names, rows, logicals)
        except ConnectorError:
            # The statement itself may have run; the transaction it ran in is spent.
            # A rollback here is what keeps the connection usable after a refused
            # read: an engine that aborted the transaction refuses every later
            # statement until it is rolled back.
            self._rollback()
            raise
        except Exception as error:  # the driver's own error type, deliberately broad
            self._rollback()
            raise QueryFailedError(self.dialect.engine, _message(error), query=statement) from error
        finally:
            with contextlib.suppress(Exception):
                cursor.close()

    def _meta(self, entry: Sequence[Any]) -> ColumnMeta:
        """Read one DB-API description row into a :class:`ColumnMeta`."""
        name = str(entry[0])
        type_code = entry[1] if len(entry) > 1 else None
        precision = entry[DESCRIPTION_PRECISION] if len(entry) > DESCRIPTION_PRECISION else None
        scale = entry[DESCRIPTION_SCALE] if len(entry) > DESCRIPTION_SCALE else None
        return ColumnMeta(
            name=name,
            type_name=_type_name(type_code),
            precision=int(precision) if isinstance(precision, int) else None,
            scale=int(scale) if isinstance(scale, int) else None,
        )

    def _batch(
        self, names: Sequence[str], rows: Sequence[Sequence[Any]], logicals: Sequence[LogicalType]
    ) -> pa.RecordBatch:
        """Build one Arrow batch, with every column's type pinned across batches."""
        arrays: list[pa.Array] = []
        for index, name in enumerate(names):
            values = [row[index] if index < len(row) else None for row in rows]
            logical = self._pinned.get(index, logicals[index])
            if logical.kind is LogicalKind.NULL:
                sample = next((value for value in values if value is not None), None)
                logical = infer_from_value(sample) or logical
            if logical.kind is LogicalKind.DECIMAL and (
                logical.precision is None or logical.scale is None
            ):
                logical = fit_decimal(values, column=name, engine=self.dialect.engine)
            self._pinned.setdefault(index, logical)
            coerced = [
                coerce_value(
                    value,
                    logical,
                    column=name,
                    engine=self.dialect.engine,
                    allow_float_decimal=self.allow_float_decimal,
                )
                for value in values
            ]
            arrays.append(pa.array(coerced, type=logical.arrow()))
        return pa.RecordBatch.from_arrays(arrays, names=list(names))

    # ---- inspection ----------------------------------------------------

    def tables(
        self, *, count_rows: bool = False, schema: str | None = None
    ) -> tuple[TableInfo, ...]:
        """Every table the login can see, with its columns.

        ``count_rows`` runs a real ``COUNT(*)`` per table, which on a large server
        table is a full scan; it defaults to ``False`` and the row count is left
        ``None`` rather than filled from a catalogue estimate that would be read
        as exact.
        """
        request = IntrospectRequest(
            schema=schema or (self.profile.schema or None), count_rows=count_rows
        )
        try:
            return self.dialect.introspect(self.connection, request)
        except ConnectorError:
            raise
        except Exception as error:  # the driver's own error type, deliberately broad
            raise QueryFailedError(self.dialect.engine, _message(error)) from error

    def describe(
        self, query: str, params: Sequence[object] | None = None
    ) -> tuple[ColumnInfo, ...]:
        """The columns a query returns, read from the cursor's description."""
        statement = self._assert_select(query)
        cursor = self._cursor(1)
        try:
            self._execute(cursor, statement, params)
            description = list(getattr(cursor, "description", None) or ())
        except ConnectorError:
            raise
        except Exception as error:  # the driver's own error type, deliberately broad
            raise QueryFailedError(self.dialect.engine, _message(error), query=statement) from error
        finally:
            with contextlib.suppress(Exception):
                cursor.close()
        return tuple(
            ColumnInfo(
                name=str(entry[0]),
                type_name=str(self.dialect.types.resolve(self._meta(entry)).kind),
                nullable=True,
            )
            for entry in description
        )

    def count(self, query: str, params: Sequence[object] | None = None) -> int:
        """Count the rows a query returns, without materialising them."""
        statement = self._assert_select(query)
        wrapped = f"SELECT COUNT(*) FROM ({statement}) {COUNT_ALIAS}"
        cursor = self._cursor(1)
        try:
            self._execute(cursor, wrapped, params)
            row = cursor.fetchone()
        except ConnectorError:
            raise
        except Exception as error:  # the driver's own error type, deliberately broad
            raise QueryFailedError(self.dialect.engine, _message(error), query=wrapped) from error
        finally:
            with contextlib.suppress(Exception):
                cursor.close()
        return int(row[0]) if row else 0

    def select_all(
        self,
        table: str,
        *,
        columns: Sequence[str] | None = None,
        schema: str | None = None,
        limit: int | None = None,
    ) -> str:
        """Build ``SELECT <quoted columns> FROM <quoted table>`` with no value in the text."""
        target = f"{schema}.{table}" if schema else table
        projection = ", ".join(self.quote(column) for column in columns) if columns else "*"
        if limit is None:
            return f"SELECT {projection} FROM {self.quote(target)}"
        if limit <= 0:
            raise ConnectorError(
                "the row limit must be positive",
                code="OMNI-CON-018",
                context={"limit": limit},
            )
        # The limit is spelled the way this engine spells it. ``FETCH FIRST`` on
        # MySQL or SQL Server is not a limit, it is a syntax error.
        prefix = self.dialect.limit_prefix.format(count=int(limit))
        suffix = self.dialect.limit_suffix.format(count=int(limit))
        tail = f" {suffix}" if suffix else ""
        return f"SELECT {prefix}{projection} FROM {self.quote(target)}{tail}"

    def pushdown(self, table: str, where: str, *, column: str = "") -> PushdownReport:
        """Measure how much filtering the server did itself, for a trusted filter text.

        ``where`` is pasted into the statement, so it is checked first: no comment,
        no second statement and no writing word. Anything that comes from a user
        or a file belongs in :meth:`pushdown_filter`, which sends the value apart
        from the text.
        """
        refusal = _write_marker(where)
        if refusal or ";" in _outside_quotes(where):
            raise ConnectorError(
                "the filter text may not hold a comment, a second statement or a write",
                code="OMNI-CON-017",
                context={"where": where[:200], "refused": refusal or ";"},
            )
        return self._pushdown(table, where, (), column)

    def pushdown_filter(
        self, table: str, column: str, op: str, value: object = None
    ) -> PushdownReport:
        """The same measurement for one structured condition: a column, an operator, a value.

        The column is quoted as an identifier and the value travels as a parameter,
        so nothing the caller passes can become SQL.
        """
        symbol = op.strip().upper()
        if symbol not in FILTER_OPERATORS:
            raise ConnectorError(
                "unknown filter operator",
                code="OMNI-CON-017",
                context={"operator": op[:20]},
            )
        name = self.quote(column)
        if symbol in {"IS NULL", "IS NOT NULL"}:
            return self._pushdown(table, f"{name} {symbol}", (), column)
        marker = self.placeholders(1)
        return self._pushdown(table, f"{name} {symbol} {marker}", (value,), column)

    def _pushdown(
        self, table: str, where: str, params: Sequence[object], column: str
    ) -> PushdownReport:
        target = self.quote(table)
        statement = f"SELECT * FROM {target} WHERE {where}"
        rows_in_source = self.count(f"SELECT * FROM {target}")
        rows_delivered = self.count(statement, params or None)
        try:
            plan = self.dialect.explain(self.connection, statement, params or None)
        except Exception as error:
            plan = (f"plan unavailable: {_message(error)}",)
        if column and not any(column.lower() in line.lower() for line in plan):
            plan = (*plan, f"no index reported for {column}")
        return PushdownReport(
            table=table,
            filter_expression=where,
            rows_in_source=rows_in_source,
            rows_delivered=rows_delivered,
            plan=plan,
        )

    def stream_totals(self, query: str, *, batch_size: int | None = None) -> dict[str, Any]:
        """Read a query end to end and report the batches and the rows seen."""
        started = time.perf_counter()
        batches = 0
        rows = 0
        largest = 0
        for batch in self.batches(query, batch_size=batch_size):
            batches += 1
            rows += batch.num_rows
            largest = max(largest, batch.nbytes)
        return {
            "query": query,
            "batches": batches,
            "rows": rows,
            "batch_size": self.batch_size if batch_size is None else batch_size,
            "largest_batch_bytes": largest,
            "seconds": round(time.perf_counter() - started, 3),
        }

    # ---- the proof -----------------------------------------------------

    def read_only_proof(self, table: str | None = None) -> ReadOnlyProof:
        """Try every write this engine allows a probe to make, and record the answer.

        Each statement runs inside the open transaction and is rolled back whether
        it was refused or accepted, so a probe can never leave a row behind. A
        refusal counts only when the engine's own read-only signal says so: a
        write that failed because a column is missing proves nothing and is
        recorded as unproven.
        """
        target, column, kind = self._probe_target(table)
        statements = self.dialect.probes(target, column, kind)
        attempts: list[WriteAttempt] = []
        for statement, statement_kind in statements:
            cursor = None
            try:
                cursor = self.connection.cursor()
                cursor.execute(statement)
            except Exception as error:  # the driver's own error type, deliberately broad
                reason = self.dialect.refusal(error)
                attempts.append(
                    WriteAttempt(
                        statement=statement,
                        kind=statement_kind,
                        refused=reason is not None,
                        error=reason or f"refused, but not by a read-only guard: {_message(error)}",
                    )
                )
            else:
                attempts.append(
                    WriteAttempt(
                        statement=statement,
                        kind=statement_kind,
                        refused=False,
                        error="the write was accepted and then rolled back",
                    )
                )
            finally:
                if cursor is not None:
                    with contextlib.suppress(Exception):
                        cursor.close()
                self._rollback()
        return ReadOnlyProof(
            connector=f"{self.dialect.engine}:{self.profile.database}",
            attempts=tuple(attempts),
        )

    def _rollback(self) -> None:
        """Undo whatever the last probe did, if the driver supports a rollback."""
        rollback = getattr(self.connection, "rollback", None)
        if callable(rollback):
            with contextlib.suppress(Exception):
                rollback()
        if self.dialect.rearm is not None:
            with contextlib.suppress(Exception):
                self.dialect.rearm(self.connection)

    def _probe_target(self, table: str | None) -> tuple[str, str, LogicalKind]:
        """Find a real table and column to attempt writes against."""
        tables = self.tables(count_rows=False)
        if table is not None:
            chosen = next((item for item in tables if item.name == table), None)
            if chosen is None or not chosen.columns:
                raise ConnectorError(
                    "the probe table is not visible to this login",
                    code="OMNI-CON-019",
                    context={"table": table},
                )
        elif tables and tables[0].columns:
            chosen = tables[0]
        else:
            raise ConnectorError(
                "there is no table to attempt a write against",
                code="OMNI-CON-019",
                context={"database": self.profile.database},
            )
        qualified = f"{chosen.schema}.{chosen.name}" if chosen.schema else chosen.name
        first = chosen.columns[0]
        logical = self.dialect.types.resolve(ColumnMeta(name=first.name, type_name=first.type_name))
        return qualified, first.name, logical.kind


def _type_name(type_code: object) -> str:
    """The driver's name for a type code, as far as it can be recovered."""
    if isinstance(type_code, str):
        return type_code
    for attribute in ("__name__", "name"):
        name = getattr(type_code, attribute, None)
        if isinstance(name, str) and name:
            return name
    return str(type_code or "")


_SECRET_PATTERNS: Final = (
    re.compile(
        r"(?i)(password|passwd|pwd|secret|token|apikey|api_key)(\s*[=:]\s*)(\"[^\"]*\"|'[^']*'|\{[^}]*\}|[^\s;,&]+)"
    ),
    re.compile(r"(?i)([a-z][a-z0-9+.\-]*://[^/\s:@]*:)([^@\s/]+)(@)"),
)


def scrub(text: str, *secrets: str) -> str:
    """Remove a password, or a DSN's password part, from a message before it is shown."""
    cleaned = text
    for secret in secrets:
        if secret:
            cleaned = cleaned.replace(secret, "***")
    cleaned = _SECRET_PATTERNS[0].sub(lambda m: f"{m.group(1)}{m.group(2)}***", cleaned)
    return _SECRET_PATTERNS[1].sub(lambda m: f"{m.group(1)}***{m.group(3)}", cleaned)


def _message(error: BaseException) -> str:
    """The driver's own message, without a traceback and without any password in it."""
    text = str(error).strip()
    return scrub(text or type(error).__name__)


#: Operators :meth:`DbapiConnector.pushdown_filter` accepts.
FILTER_OPERATORS: Final[frozenset[str]] = frozenset(
    {"=", "<>", "!=", "<", "<=", ">", ">=", "LIKE", "IS NULL", "IS NOT NULL"}
)
_WRITE_WORDS: Final[frozenset[str]] = frozenset(
    {
        "into", "returning", "analyze", "insert", "update", "delete", "merge", "drop",
        "alter", "create", "truncate", "grant", "revoke", "exec", "execute", "call",
        "copy", "replace", "lock", "vacuum", "set", "begin", "commit", "rollback",
    }
)  # fmt: skip
_LITERAL = re.compile(r"'(?:[^']|'')*'|\"(?:[^\"]|\"\")*\"|`[^`]*`|\[[^\]]*\]")


def _outside_quotes(text: str) -> str:
    """The text with string literals and quoted names blanked out."""
    return _LITERAL.sub(" ", text)


def _write_marker(text: str) -> str:
    """The first comment or writing word found outside quotes, or an empty string."""
    bare = _outside_quotes(text)
    for comment in ("--", "/*", "*/", "#"):
        if comment in bare:
            return comment
    for word in re.findall(r"[A-Za-z_]+", bare):
        if word.lower() in _WRITE_WORDS:
            return str(word.lower())
    return ""


PROBE_LITERALS: Final[dict[LogicalKind, str]] = {
    LogicalKind.INTEGER: "0",
    LogicalKind.DECIMAL: "0",
    LogicalKind.FLOAT: "0",
    LogicalKind.BOOLEAN: "1",
    LogicalKind.DATE: "CURRENT_DATE",
    LogicalKind.TIMESTAMP: "CURRENT_TIMESTAMP",
    LogicalKind.TIMESTAMP_TZ: "CURRENT_TIMESTAMP",
    LogicalKind.TIME: "CURRENT_TIME",
    LogicalKind.BINARY: "NULL",
}


def probe_literal(kind: LogicalKind, *, quote: str = "'") -> str:
    """A literal of the right shape for one column, used only by the write probes."""
    return PROBE_LITERALS.get(kind, f"{quote}omni probe{quote}")
