"""Oracle through `oracledb` in thin mode: no client libraries, one read-only transaction.

Thin mode means the driver is pure Python and a Windows machine needs no Oracle
Instant Client installed, which is what makes this connector shippable. The
read-only guard is ``SET TRANSACTION READ ONLY``: inside it Oracle refuses an
INSERT, an UPDATE and a DELETE with ``ORA-01456``. The transaction ends at the
rollback that follows each probe, so the guard is set again afterwards; a
connection that quietly fell back to read-write between probes would make the
proof meaningless.

DDL is not probed here: Oracle commits implicitly before a DDL statement, so a
probe could leave a table behind. The allowlist refuses DDL before it is sent, and
the tests assert that refusal.
"""

from __future__ import annotations

import contextlib
from collections.abc import Sequence
from typing import Any, Final

from omni.connectors.base import ColumnInfo, ConnectorError, TableInfo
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

ENGINE: Final[str] = "oracle"
SPEC: Final[DriverSpec] = DriverSpec(
    engine=ENGINE,
    modules=("oracledb",),
    install="pip install oracledb",
    paramstyle="named",
    quote='"',
)
READ_ONLY_SQL: Final[str] = "SET TRANSACTION READ ONLY"
READ_ONLY_ORA: Final[int] = 1456
DEFAULT_OWNER: Final[str] = ""
CONNECT_TIMEOUT_SECONDS: Final[int] = 10

TYPE_RULES: Final[dict[str, LogicalType]] = {
    "VARCHAR2": LogicalType(LogicalKind.TEXT),
    "NVARCHAR2": LogicalType(LogicalKind.TEXT),
    "CHAR": LogicalType(LogicalKind.TEXT),
    "NCHAR": LogicalType(LogicalKind.TEXT),
    "CLOB": LogicalType(LogicalKind.TEXT),
    "NCLOB": LogicalType(LogicalKind.TEXT),
    "LONG": LogicalType(LogicalKind.TEXT),
    "ROWID": LogicalType(LogicalKind.TEXT),
    "UROWID": LogicalType(LogicalKind.TEXT),
    "XMLTYPE": LogicalType(LogicalKind.TEXT),
    "NUMBER": LogicalType(LogicalKind.DECIMAL),
    "INTEGER": LogicalType(LogicalKind.DECIMAL),
    "BINARY_FLOAT": LogicalType(LogicalKind.FLOAT),
    "BINARY_DOUBLE": LogicalType(LogicalKind.FLOAT),
    "FLOAT": LogicalType(LogicalKind.FLOAT),
    "DATE": LogicalType(LogicalKind.TIMESTAMP),
    "TIMESTAMP": LogicalType(LogicalKind.TIMESTAMP),
    "TIMESTAMP WITHOUT TIME ZONE": LogicalType(LogicalKind.TIMESTAMP),
    "TIMESTAMP WITH TIME ZONE": LogicalType(LogicalKind.TIMESTAMP_TZ),
    "TIMESTAMP WITH LOCAL TIME ZONE": LogicalType(LogicalKind.TIMESTAMP_TZ),
    "INTERVAL DAY TO SECOND": LogicalType(LogicalKind.DURATION),
    "INTERVAL YEAR TO MONTH": LogicalType(LogicalKind.DURATION),
    "BLOB": LogicalType(LogicalKind.BINARY),
    "RAW": LogicalType(LogicalKind.BINARY),
    "LONG RAW": LogicalType(LogicalKind.BINARY),
    "BFILE": LogicalType(LogicalKind.BINARY),
    "JSON": LogicalType(LogicalKind.JSON),
    # oracledb reports its own DbType objects when a query is described.
    "DB_TYPE_VARCHAR": LogicalType(LogicalKind.TEXT),
    "DB_TYPE_NVARCHAR": LogicalType(LogicalKind.TEXT),
    "DB_TYPE_CHAR": LogicalType(LogicalKind.TEXT),
    "DB_TYPE_NCHAR": LogicalType(LogicalKind.TEXT),
    "DB_TYPE_CLOB": LogicalType(LogicalKind.TEXT),
    "DB_TYPE_NCLOB": LogicalType(LogicalKind.TEXT),
    "DB_TYPE_LONG": LogicalType(LogicalKind.TEXT),
    "DB_TYPE_ROWID": LogicalType(LogicalKind.TEXT),
    "DB_TYPE_NUMBER": LogicalType(LogicalKind.DECIMAL),
    "DB_TYPE_BINARY_FLOAT": LogicalType(LogicalKind.FLOAT),
    "DB_TYPE_BINARY_DOUBLE": LogicalType(LogicalKind.FLOAT),
    "DB_TYPE_DATE": LogicalType(LogicalKind.TIMESTAMP),
    "DB_TYPE_TIMESTAMP": LogicalType(LogicalKind.TIMESTAMP),
    "DB_TYPE_TIMESTAMP_TZ": LogicalType(LogicalKind.TIMESTAMP_TZ),
    "DB_TYPE_TIMESTAMP_LTZ": LogicalType(LogicalKind.TIMESTAMP_TZ),
    "DB_TYPE_INTERVAL_DS": LogicalType(LogicalKind.DURATION),
    "DB_TYPE_INTERVAL_YM": LogicalType(LogicalKind.DURATION),
    "DB_TYPE_BLOB": LogicalType(LogicalKind.BINARY),
    "DB_TYPE_RAW": LogicalType(LogicalKind.BINARY),
    "DB_TYPE_JSON": LogicalType(LogicalKind.JSON),
}

TYPES: Final[TypeMap] = TypeMap(engine=ENGINE, rules=TYPE_RULES)


def connect(profile: ConnectionProfile, driver: Any, password: str | None) -> Any:
    """Open a thin-mode connection to the service name in the profile."""
    kwargs: dict[str, Any] = {
        "user": profile.user,
        "dsn": _dsn(profile),
        "tcp_connect_timeout": float(connect_timeout(profile, CONNECT_TIMEOUT_SECONDS)),
    }
    if password is not None:
        kwargs["password"] = password
    for key, value in profile.options.items():
        if key in {"connect_timeout", "password"}:
            continue
        kwargs[key] = value
    connection = driver.connect(**kwargs)
    if hasattr(connection, "autocommit"):
        connection.autocommit = False
    # A CLOB read as a LOB object would hand a pointer to the batch builder
    # instead of text, so ask the driver for str and bytes directly.
    if hasattr(connection, "fetch_lobs"):
        connection.fetch_lobs = False
    return connection


def _dsn(profile: ConnectionProfile) -> str:
    """``host:port/service``, the easy-connect form thin mode understands."""
    if not profile.host:
        raise ConnectorError(
            "the Oracle profile needs a host and a service name",
            code="OMNI-CON-062",
            context={"engine": ENGINE, "database": profile.database},
        )
    port = profile.effective_port or 1521
    service = profile.database.strip()
    return f"{profile.host}:{port}/{service}" if service else f"{profile.host}:{port}"


def guard(connection: Any) -> tuple[str, ...]:
    """Start the read-only transaction that Oracle refuses DML inside of."""
    cursor = connection.cursor()
    try:
        cursor.execute(READ_ONLY_SQL)
    finally:
        _close(cursor)
    return ("SET TRANSACTION READ ONLY (Oracle answers DML with ORA-01456)",)


def rearm(connection: Any) -> None:
    """Set the read-only transaction again after the rollback that ended it."""
    guard(connection)


def _close(cursor: Any) -> None:
    """Close a cursor, ignoring a driver that already closed it."""
    with contextlib.suppress(Exception):
        cursor.close()


def open_cursor(connection: Any, batch_size: int, driver: Any) -> Any:
    """A cursor whose array size is the batch size, so prefetch matches the reader."""
    del driver
    cursor = connection.cursor()
    if hasattr(cursor, "arraysize"):
        cursor.arraysize = batch_size
    if hasattr(cursor, "prefetchrows"):
        cursor.prefetchrows = batch_size + 1
    return cursor


def introspect(connection: Any, request: IntrospectRequest) -> tuple[TableInfo, ...]:
    """Read tables and columns from ``ALL_TABLES`` and ``ALL_TAB_COLUMNS``."""
    owner = (request.schema or DEFAULT_OWNER or _current_schema(connection)).upper()
    sql = (
        "SELECT owner, table_name FROM all_tables WHERE owner = :1 "
        "AND (iot_type IS NULL OR iot_type = 'IOT') ORDER BY table_name"
    )
    cursor = connection.cursor()
    try:
        cursor.execute(sql, (owner,))
        rows = cursor.fetchall() or []
        found: list[TableInfo] = []
        for owner_name, table_name in rows:
            columns = _columns(connection, str(owner_name), str(table_name))
            count = (
                _count(connection, str(owner_name), str(table_name)) if request.count_rows else None
            )
            found.append(
                TableInfo(
                    name=str(table_name),
                    columns=columns,
                    row_count=count,
                    schema=str(owner_name),
                )
            )
        return tuple(found)
    finally:
        _close(cursor)


def _current_schema(connection: Any) -> str:
    """The schema the login is pointed at."""
    cursor = connection.cursor()
    try:
        cursor.execute("SELECT SYS_CONTEXT('USERENV', 'CURRENT_SCHEMA') FROM dual")
        row = cursor.fetchone()
        return str(row[0]) if row and row[0] else ""
    finally:
        _close(cursor)


def _columns(connection: Any, owner: str, table: str) -> tuple[ColumnInfo, ...]:
    """The columns of one table, in column order, with NUMBER precision kept."""
    sql = (
        "SELECT column_name, data_type, data_precision, data_scale, nullable "
        "FROM all_tab_columns WHERE owner = :1 AND table_name = :2 ORDER BY column_id"
    )
    cursor = connection.cursor()
    try:
        cursor.execute(sql, (owner, table))
        rows = cursor.fetchall() or []
        result: list[ColumnInfo] = []
        for name, data_type, precision, scale, nullable in rows:
            declared = str(data_type).upper()
            if declared == "NUMBER" and precision is not None:
                declared = f"NUMBER({precision},{scale if scale is not None else 0})"
            result.append(
                ColumnInfo(
                    name=str(name),
                    type_name=declared,
                    nullable=str(nullable).upper() != "N",
                )
            )
        return tuple(result)
    finally:
        _close(cursor)


def _count(connection: Any, owner: str, table: str) -> int:
    """An exact row count, asked for only when the caller wants one."""
    cursor = connection.cursor()
    try:
        cursor.execute(f"SELECT COUNT(*) FROM {quote_identifier(f'{owner}.{table}')}")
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
    """The engine's read-only refusal, recognised by ORA-01456."""
    code = _ora_code(error)
    if code == READ_ONLY_ORA:
        return f"the server refused it: {_text(error)}"
    text = _text(error).lower()
    if "read only transaction" in text or "read-only transaction" in text:
        return f"the server refused it: {_text(error)}"
    return None


def _ora_code(error: BaseException) -> int | None:
    """The ORA number, from the driver's error object or its message."""
    args = getattr(error, "args", ())
    if args:
        first = args[0]
        code = getattr(first, "code", None)
        if isinstance(code, int):
            return code
        text = str(first)
        marker = text.find("ORA-")
        if marker >= 0:
            digits = text[marker + 4 : marker + 9]
            if digits.isdigit():
                return int(digits)
    return None


def _text(error: BaseException) -> str:
    """The driver's message without its traceback."""
    return str(error).strip() or type(error).__name__


def explain(connection: Any, query: str, params: Sequence[object] | None = None) -> tuple[str, ...]:
    """Put the plan in PLAN_TABLE and read it back through DBMS_XPLAN.

    Oracle accepts a bind placeholder in ``EXPLAIN PLAN FOR`` without a value, so
    the parameters are not needed here; they are accepted for the shared shape.
    """
    del params
    cursor = connection.cursor()
    try:
        cursor.execute(f"EXPLAIN PLAN FOR {query}")
        cursor.execute(
            "SELECT plan_table_output FROM TABLE(DBMS_XPLAN.DISPLAY(NULL, NULL, 'BASIC'))"
        )
        rows = cursor.fetchall() or []
        return tuple(str(row[0]).rstrip() for row in rows if row and row[0])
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
    rearm=rearm,
    health_query="SELECT 1 FROM dual",
    guard_note="Oracle refuses DML inside SET TRANSACTION READ ONLY with ORA-01456",
)
