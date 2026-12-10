"""SQL Server: no read-only session, so the proof says so instead of pretending.

SQL Server has no read-only transaction. The honest design is therefore three
things and no claim: the statement allowlist refuses every write before it is
sent, the connection asks for a read-only intent and a read-only login is what the
documentation recommends, and the probe records what the server actually answered.
When the login holds only ``db_datareader``, the server refuses with error 229 and
the proof passes; when the login can write, the probe is accepted, rolled back,
and recorded as *not* proven.

DDL is not probed: a create or drop statement commits its own transaction in SQL
Server, so a probe could leave an object behind.
"""

from __future__ import annotations

import contextlib
from collections.abc import Sequence
from typing import Any, Final

from omni.connectors.base import ColumnInfo, TableInfo
from omni.connectors.dbapi import (
    Dialect,
    DriverSpec,
    IntrospectRequest,
    LogicalKind,
    LogicalType,
    TypeMap,
    connect_timeout,
    probe_literal,
    quote_identifier,
)
from omni.connectors.profiles import ConnectionProfile

ENGINE: Final[str] = "sqlserver"
SPEC: Final[DriverSpec] = DriverSpec(
    engine=ENGINE,
    modules=("pyodbc", "pytds"),
    install="pip install pyodbc",
    paramstyle="qmark",
    quote='"',
)
DEFAULT_ODBC_DRIVER: Final[str] = "ODBC Driver 18 for SQL Server"
ODBC_DRIVER_FALLBACKS: Final[tuple[str, ...]] = (
    "ODBC Driver 18 for SQL Server",
    "ODBC Driver 17 for SQL Server",
    "ODBC Driver 13 for SQL Server",
    "SQL Server Native Client 11.0",
    "FreeTDS",
)
CONNECT_TIMEOUT_SECONDS: Final[int] = 10
#: Errors that mean "the login is not allowed to write", which is enforcement.
PERMISSION_ERRORS: Final[frozenset[int]] = frozenset({229, 230, 262, 297, 300})
#: Errors that mean "this database is read-only", which is also enforcement.
READ_ONLY_DATABASE_ERRORS: Final[frozenset[int]] = frozenset({3906, 3902, 3903})

#: pyodbc reports the Python type it will produce, so these are its own names.
TYPE_RULES: Final[dict[str, LogicalType]] = {
    "BOOL": LogicalType(LogicalKind.BOOLEAN),
    "BOOLEAN": LogicalType(LogicalKind.BOOLEAN),
    "INT": LogicalType(LogicalKind.INTEGER),
    "INTEGER": LogicalType(LogicalKind.INTEGER),
    "BIGINT": LogicalType(LogicalKind.INTEGER),
    "SMALLINT": LogicalType(LogicalKind.INTEGER),
    "TINYINT": LogicalType(LogicalKind.INTEGER),
    "DECIMAL": LogicalType(LogicalKind.DECIMAL),
    "NUMERIC": LogicalType(LogicalKind.DECIMAL),
    "MONEY": LogicalType(LogicalKind.DECIMAL, 19, 4),
    "SMALLMONEY": LogicalType(LogicalKind.DECIMAL, 10, 4),
    "FLOAT": LogicalType(LogicalKind.FLOAT),
    "REAL": LogicalType(LogicalKind.FLOAT),
    "STR": LogicalType(LogicalKind.TEXT),
    "TEXT": LogicalType(LogicalKind.TEXT),
    "VARCHAR": LogicalType(LogicalKind.TEXT),
    "NVARCHAR": LogicalType(LogicalKind.TEXT),
    "CHAR": LogicalType(LogicalKind.TEXT),
    "NCHAR": LogicalType(LogicalKind.TEXT),
    "UNIQUEIDENTIFIER": LogicalType(LogicalKind.TEXT),
    "XML": LogicalType(LogicalKind.TEXT),
    "DATETIME": LogicalType(LogicalKind.TIMESTAMP),
    "DATETIME2": LogicalType(LogicalKind.TIMESTAMP),
    "SMALLDATETIME": LogicalType(LogicalKind.TIMESTAMP),
    "DATE": LogicalType(LogicalKind.DATE),
    "TIME": LogicalType(LogicalKind.TIME),
    "DATETIMEOFFSET": LogicalType(LogicalKind.TIMESTAMP_TZ),
    "BYTES": LogicalType(LogicalKind.BINARY),
    "BYTEARRAY": LogicalType(LogicalKind.BINARY),
    "VARBINARY": LogicalType(LogicalKind.BINARY),
    "BINARY": LogicalType(LogicalKind.BINARY),
    "IMAGE": LogicalType(LogicalKind.BINARY),
    "ROWVERSION": LogicalType(LogicalKind.BINARY),
}

TYPES: Final[TypeMap] = TypeMap(engine=ENGINE, rules=TYPE_RULES)


def connect(profile: ConnectionProfile, driver: Any, password: str | None) -> Any:
    """Open the connection through pyodbc when present, python-tds otherwise."""
    module_name = str(getattr(driver, "__name__", ""))
    if module_name.startswith("pytds"):
        return _connect_pytds(profile, driver, password)
    return _connect_pyodbc(profile, driver, password)


def _connect_pyodbc(profile: ConnectionProfile, driver: Any, password: str | None) -> Any:
    """Build the ODBC connection string from the profile, with the driver's own quoting."""
    options = dict(profile.options)
    odbc_driver = options.pop("odbc_driver", "") or _pick_odbc_driver(driver)
    port = profile.effective_port
    server = f"{profile.host},{port}" if port else profile.host
    pairs: list[tuple[str, str]] = [
        ("SERVER", server),
        ("DATABASE", profile.database),
        ("UID", profile.user),
        ("TrustServerCertificate", options.pop("TrustServerCertificate", "yes")),
        ("Encrypt", options.pop("Encrypt", "yes")),
        ("Connection Timeout", str(connect_timeout(profile, CONNECT_TIMEOUT_SECONDS))),
    ]
    if password is not None:
        pairs.append(("PWD", password))
    pairs.extend((key, value) for key, value in options.items())
    # The driver name is the one value that is always braced, and its own braces
    # are not escaped; every other value is escaped only when it needs to be.
    parts = [f"DRIVER={{{odbc_driver}}}"]
    parts.extend(f"{key}={_escape_odbc(value)}" for key, value in pairs if value != "")
    return driver.connect(";".join(parts), autocommit=False)


def _escape_odbc(value: str) -> str:
    """Wrap a value that holds a semicolon or braces, as ODBC requires."""
    text = str(value)
    if any(character in text for character in (";", "{", "}")):
        return "{" + text.replace("}", "}}") + "}"
    return text


def _pick_odbc_driver(driver: Any) -> str:
    """Use the newest ODBC driver this machine actually has."""
    try:
        installed = {str(name) for name in driver.drivers()}
    except Exception:
        installed = set()
    for candidate in ODBC_DRIVER_FALLBACKS:
        if candidate in installed:
            return candidate
    return DEFAULT_ODBC_DRIVER


def _connect_pytds(profile: ConnectionProfile, driver: Any, password: str | None) -> Any:
    """python-tds takes keyword arguments rather than a connection string."""
    kwargs: dict[str, Any] = {
        "server": profile.host,
        "database": profile.database,
        "user": profile.user,
        "login_timeout": connect_timeout(profile, CONNECT_TIMEOUT_SECONDS),
    }
    if profile.effective_port is not None:
        kwargs["port"] = profile.effective_port
    if password is not None:
        kwargs["password"] = password
    for key, value in profile.options.items():
        if key in {"connect_timeout", "password", "odbc_driver"}:
            continue
        kwargs[key] = value
    connection = driver.connect(**kwargs)
    if hasattr(connection, "autocommit"):
        connection.autocommit = False
    return connection


def guard(connection: Any) -> tuple[str, ...]:
    """There is no read-only session on SQL Server; say so instead of claiming one."""
    if hasattr(connection, "autocommit"):
        connection.autocommit = False
    return (
        "no engine-level read-only session exists on SQL Server: the allowlist refuses "
        "writes, and the proof records what the login is allowed to do",
    )


def _close(cursor: Any) -> None:
    """Close a cursor, ignoring a driver that already closed it."""
    with contextlib.suppress(Exception):
        cursor.close()


def open_cursor(connection: Any, batch_size: int, driver: Any) -> Any:
    """A forward-only cursor, read in ``fetchmany`` chunks."""
    del driver
    cursor = connection.cursor()
    if hasattr(cursor, "arraysize"):
        cursor.arraysize = batch_size
    return cursor


def introspect(connection: Any, request: IntrospectRequest) -> tuple[TableInfo, ...]:
    """Read tables and columns from the catalogue views."""
    sql = (
        "SELECT s.name, t.name FROM sys.tables t "
        "JOIN sys.schemas s ON s.schema_id = t.schema_id WHERE t.is_ms_shipped = 0"
    )
    params: tuple[object, ...] = ()
    if request.schema:
        sql += " AND s.name = ?"
        params = (request.schema,)
    sql += " ORDER BY s.name, t.name"
    cursor = connection.cursor()
    try:
        cursor.execute(sql, params) if params else cursor.execute(sql)
        rows = cursor.fetchall() or []
        found: list[TableInfo] = []
        for schema_name, table_name in rows:
            columns = _columns(connection, str(schema_name), str(table_name))
            count = (
                _count(connection, str(schema_name), str(table_name))
                if request.count_rows
                else None
            )
            found.append(
                TableInfo(
                    name=str(table_name),
                    columns=columns,
                    row_count=count,
                    schema=str(schema_name),
                )
            )
        return tuple(found)
    finally:
        _close(cursor)


def _columns(connection: Any, schema: str, table: str) -> tuple[ColumnInfo, ...]:
    """The columns of one table, in column order."""
    sql = (
        "SELECT c.name, ty.name, c.precision, c.scale, c.is_nullable FROM sys.columns c "
        "JOIN sys.types ty ON ty.user_type_id = c.user_type_id "
        "WHERE c.object_id = OBJECT_ID(?) ORDER BY c.column_id"
    )
    cursor = connection.cursor()
    try:
        cursor.execute(sql, (f"{schema}.{table}",))
        rows = cursor.fetchall() or []
        result: list[ColumnInfo] = []
        for name, type_name, precision, scale, nullable in rows:
            declared = str(type_name).upper()
            if declared in {"DECIMAL", "NUMERIC"} and precision is not None:
                declared = f"{declared}({precision},{scale or 0})"
            result.append(
                ColumnInfo(
                    name=str(name),
                    type_name=declared,
                    nullable=bool(nullable),
                )
            )
        return tuple(result)
    finally:
        _close(cursor)


def _count(connection: Any, schema: str, table: str) -> int:
    """An exact row count, asked for only when the caller wants one."""
    cursor = connection.cursor()
    try:
        cursor.execute(f"SELECT COUNT(*) FROM {quote_identifier(f'{schema}.{table}')}")
        row = cursor.fetchone()
        return int(row[0]) if row else 0
    finally:
        _close(cursor)


def probes(table: str, column: str, kind: LogicalKind) -> tuple[tuple[str, str], ...]:
    """The write statements a probe runs. DDL is absent on purpose: it commits itself."""
    target = quote_identifier(table)
    quoted_column = quote_identifier(column)
    literal = probe_literal(kind)
    return (
        (f"INSERT INTO {target} ({quoted_column}) VALUES ({literal})", "insert"),
        (f"UPDATE {target} SET {quoted_column} = {literal}", "update"),
        (f"DELETE FROM {target} WHERE {quoted_column} = {literal}", "delete"),
    )


def refusal(error: BaseException) -> str | None:
    """A permission refusal or a read-only database counts as enforcement."""
    number = _error_number(error)
    if number is not None and number in PERMISSION_ERRORS:
        return f"the server refused it for this login: {_text(error)}"
    if number is not None and number in READ_ONLY_DATABASE_ERRORS:
        return f"the server refused it because the database is read-only: {_text(error)}"
    text = _text(error).lower()
    if "permission was denied" in text or "read-only" in text or "read only" in text:
        return f"the server refused it: {_text(error)}"
    return None


def _error_number(error: BaseException) -> int | None:
    """The SQL Server error number, from either driver's error shape."""
    number = getattr(error, "args", (None,))
    first = number[0] if number else None
    if isinstance(first, int):
        return first
    if isinstance(first, str):
        head = first.split("(", 1)[0].strip()
        if head.isdigit():
            return int(head)
    return None


def _text(error: BaseException) -> str:
    """The driver's message without its traceback."""
    return str(error).strip() or type(error).__name__


def explain(connection: Any, query: str, params: Sequence[object] | None = None) -> tuple[str, ...]:
    """The estimated plan XML, asked for in the one batch SHOWPLAN allows.

    SHOWPLAN refuses a statement carrying parameters, so a parameterised
    measurement says why it has no plan instead of sending one the server rejects.
    """
    if params:
        return ("plan unavailable: SQL Server SHOWPLAN refuses a parameterised statement",)
    cursor = connection.cursor()
    try:
        cursor.execute("SET SHOWPLAN_XML ON")
    finally:
        _close(cursor)
    try:
        cursor = connection.cursor()
        try:
            cursor.execute(query)
            row = cursor.fetchone()
        finally:
            _close(cursor)
        return (str(row[0]) if row and row[0] else "no plan returned",)
    finally:
        cursor = connection.cursor()
        try:
            cursor.execute("SET SHOWPLAN_XML OFF")
        finally:
            _close(cursor)


DIALECT: Final[Dialect] = Dialect(
    engine=ENGINE,
    spec=SPEC,
    types=TYPES,
    connect=connect,
    guard=guard,
    introspect=introspect,
    probes=probes,
    refusal=refusal,
    explain=explain,
    open_cursor=open_cursor,
    limit_prefix="TOP ({count}) ",
    limit_suffix="",
    guard_note=(
        "SQL Server has no read-only session; connect with a db_datareader login and the "
        "proof reports the permission refusal"
    ),
)
