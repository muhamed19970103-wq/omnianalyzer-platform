"""MySQL and MariaDB: an unbuffered cursor, and a read-only transaction the server keeps.

PyMySQL buffers a whole result set by default, which would defeat streaming, so
this connector asks for the unbuffered ``SSCursor`` and reads in ``fetchmany``
chunks. The session is put in read-only mode with
``SET SESSION TRANSACTION READ ONLY`` and the value is read back from
``@@session.transaction_read_only``; a write inside that transaction comes back as
error 1792.

DDL is not probed here: MySQL commits implicitly before a DDL statement, so a
probe could leave a table behind. The allowlist refuses DDL before it reaches the
server, and the tests assert that refusal.
"""

from __future__ import annotations

import contextlib
from collections.abc import Sequence
from typing import Any, Final

from omni.connectors.base import ColumnInfo, ConnectorError, TableInfo
from omni.connectors.dbapi import (
    DeclaredType,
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

ENGINE: Final[str] = "mysql"
SPEC: Final[DriverSpec] = DriverSpec(
    engine=ENGINE,
    modules=("pymysql",),
    install="pip install PyMySQL",
    paramstyle="pyformat",
    quote="`",
)
READ_ONLY_SQL: Final[str] = "SET SESSION TRANSACTION READ ONLY"
READ_BACK_SQL: Final[str] = "SELECT @@session.transaction_read_only"
LEGACY_READ_BACK_SQL: Final[str] = "SELECT @@tx_read_only"
READ_ONLY_ERRORS: Final[frozenset[int]] = frozenset({1792, 1290, 1836})
CHARSET: Final[str] = "utf8mb4"

#: PyMySQL reports a field type code; these are the codes that carry a value model.
CODE_RULES: Final[dict[str, LogicalType]] = {
    "0": LogicalType(LogicalKind.DECIMAL),
    "1": LogicalType(LogicalKind.INTEGER),
    "2": LogicalType(LogicalKind.INTEGER),
    "3": LogicalType(LogicalKind.INTEGER),
    "4": LogicalType(LogicalKind.FLOAT),
    "5": LogicalType(LogicalKind.FLOAT),
    "7": LogicalType(LogicalKind.TIMESTAMP),
    "8": LogicalType(LogicalKind.INTEGER),
    "9": LogicalType(LogicalKind.INTEGER),
    "10": LogicalType(LogicalKind.DATE),
    "11": LogicalType(LogicalKind.DURATION),
    "12": LogicalType(LogicalKind.TIMESTAMP),
    "13": LogicalType(LogicalKind.INTEGER),
    "15": LogicalType(LogicalKind.TEXT),
    "16": LogicalType(LogicalKind.BINARY),
    "245": LogicalType(LogicalKind.JSON),
    "246": LogicalType(LogicalKind.DECIMAL),
    "247": LogicalType(LogicalKind.TEXT),
    "248": LogicalType(LogicalKind.TEXT),
    "249": LogicalType(LogicalKind.BINARY),
    "250": LogicalType(LogicalKind.BINARY),
    "251": LogicalType(LogicalKind.BINARY),
    "252": LogicalType(LogicalKind.BINARY),
    "253": LogicalType(LogicalKind.TEXT),
    "254": LogicalType(LogicalKind.TEXT),
    "255": LogicalType(LogicalKind.BINARY),
}

TYPE_RULES: Final[dict[str, LogicalType]] = {
    **CODE_RULES,
    "TINYINT": LogicalType(LogicalKind.INTEGER),
    "SMALLINT": LogicalType(LogicalKind.INTEGER),
    "MEDIUMINT": LogicalType(LogicalKind.INTEGER),
    "INT": LogicalType(LogicalKind.INTEGER),
    "INTEGER": LogicalType(LogicalKind.INTEGER),
    "BIGINT": LogicalType(LogicalKind.INTEGER),
    "YEAR": LogicalType(LogicalKind.INTEGER),
    "DECIMAL": LogicalType(LogicalKind.DECIMAL),
    "NUMERIC": LogicalType(LogicalKind.DECIMAL),
    "FLOAT": LogicalType(LogicalKind.FLOAT),
    "DOUBLE": LogicalType(LogicalKind.FLOAT),
    "REAL": LogicalType(LogicalKind.FLOAT),
    "CHAR": LogicalType(LogicalKind.TEXT),
    "VARCHAR": LogicalType(LogicalKind.TEXT),
    "TINYTEXT": LogicalType(LogicalKind.TEXT),
    "TEXT": LogicalType(LogicalKind.TEXT),
    "MEDIUMTEXT": LogicalType(LogicalKind.TEXT),
    "LONGTEXT": LogicalType(LogicalKind.TEXT),
    "ENUM": LogicalType(LogicalKind.TEXT),
    "SET": LogicalType(LogicalKind.TEXT),
    "JSON": LogicalType(LogicalKind.JSON),
    "DATE": LogicalType(LogicalKind.DATE),
    "DATETIME": LogicalType(LogicalKind.TIMESTAMP),
    "TIMESTAMP": LogicalType(LogicalKind.TIMESTAMP),
    "TIME": LogicalType(LogicalKind.DURATION),
    "BINARY": LogicalType(LogicalKind.BINARY),
    "VARBINARY": LogicalType(LogicalKind.BINARY),
    "TINYBLOB": LogicalType(LogicalKind.BINARY),
    "BLOB": LogicalType(LogicalKind.BINARY),
    "MEDIUMBLOB": LogicalType(LogicalKind.BINARY),
    "LONGBLOB": LogicalType(LogicalKind.BINARY),
    "BIT": LogicalType(LogicalKind.BINARY),
    "GEOMETRY": LogicalType(LogicalKind.BINARY),
}


def _boolean_alias(declared: DeclaredType) -> LogicalType | None:
    """MySQL has no boolean type: BOOL is ``TINYINT(1)``, so that is what it means."""
    if declared.base == "TINYINT" and declared.args == (1,):
        return LogicalType(LogicalKind.BOOLEAN)
    return None


TYPES: Final[TypeMap] = TypeMap(engine=ENGINE, rules=TYPE_RULES, override=_boolean_alias)


def connect(profile: ConnectionProfile, driver: Any, password: str | None) -> Any:
    """Open a PyMySQL connection with the profile's settings."""
    kwargs: dict[str, Any] = {
        "host": profile.host or "localhost",
        "user": profile.user or None,
        "database": profile.database or None,
        "charset": CHARSET,
        "connect_timeout": connect_timeout(profile, 10),
    }
    if profile.effective_port is not None:
        kwargs["port"] = profile.effective_port
    if password is not None:
        kwargs["password"] = password
    for key, value in profile.options.items():
        if key in {"connect_timeout", "password"}:
            continue
        kwargs[key] = value
    connection = driver.connect(**kwargs)
    autocommit = getattr(connection, "autocommit", None)
    if callable(autocommit):
        autocommit(False)
    elif hasattr(connection, "autocommit"):
        connection.autocommit = False
    return connection


def guard(connection: Any) -> tuple[str, ...]:
    """Put the session in read-only mode and read the setting back."""
    cursor = connection.cursor()
    try:
        cursor.execute(READ_ONLY_SQL)
        try:
            cursor.execute(READ_BACK_SQL)
        except Exception:
            cursor.execute(LEGACY_READ_BACK_SQL)
        row = cursor.fetchone()
    finally:
        _close(cursor)
    value = str(row[0]).strip().lower() if row else ""
    if value not in {"1", "on", "true"}:
        raise ConnectorError(
            "the server did not accept the read-only session setting",
            code="OMNI-CON-061",
            context={"engine": ENGINE, "reported": value},
        )
    return ("transaction_read_only=1 (read back from the server)",)


def _close(cursor: Any) -> None:
    """Close a cursor, ignoring a driver that already closed it."""
    with contextlib.suppress(Exception):
        cursor.close()


def open_cursor(connection: Any, batch_size: int, driver: Any) -> Any:
    """Open an unbuffered cursor so a large table is not held in memory."""
    cursors = getattr(driver, "cursors", None)
    unbuffered = getattr(cursors, "SSCursor", None)
    cursor = connection.cursor(unbuffered) if unbuffered is not None else connection.cursor()
    if hasattr(cursor, "arraysize"):
        cursor.arraysize = batch_size
    return cursor


def introspect(connection: Any, request: IntrospectRequest) -> tuple[TableInfo, ...]:
    """Read tables and columns from ``information_schema``."""
    schema = request.schema or _current_schema(connection)
    sql = (
        "SELECT table_schema, table_name FROM information_schema.tables "
        "WHERE table_type = 'BASE TABLE' AND table_schema = %s ORDER BY table_name"
    )
    cursor = connection.cursor()
    try:
        cursor.execute(sql, (schema,))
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


def _current_schema(connection: Any) -> str:
    """The schema the login is pointed at."""
    cursor = connection.cursor()
    try:
        cursor.execute("SELECT DATABASE()")
        row = cursor.fetchone()
        return str(row[0]) if row and row[0] else ""
    finally:
        _close(cursor)


def _columns(connection: Any, schema: str, table: str) -> tuple[ColumnInfo, ...]:
    """The columns of one table, in ordinal order."""
    sql = (
        "SELECT column_name, column_type, data_type, numeric_precision, numeric_scale, is_nullable "
        "FROM information_schema.columns WHERE table_schema = %s AND table_name = %s "
        "ORDER BY ordinal_position"
    )
    cursor = connection.cursor()
    try:
        cursor.execute(sql, (schema, table))
        rows = cursor.fetchall() or []
        result: list[ColumnInfo] = []
        for name, column_type, data_type, _precision, _scale, nullable in rows:
            type_name = str(column_type or data_type)
            if str(data_type).upper() in {"TINYINT", "BIT"} and str(column_type).replace(
                " ", ""
            ) in {
                "tinyint(1)",
                "bit(1)",
            }:
                type_name = "BOOLEAN"
            result.append(
                ColumnInfo(
                    name=str(name),
                    type_name=type_name,
                    nullable=str(nullable).upper() != "NO",
                )
            )
        return tuple(result)
    finally:
        _close(cursor)


def _count(connection: Any, schema: str, table: str) -> int:
    """An exact row count, asked for only when the caller wants one."""
    cursor = connection.cursor()
    try:
        cursor.execute(f"SELECT COUNT(*) FROM {quote_identifier(f'{schema}.{table}', '`')}")
        row = cursor.fetchone()
        return int(row[0]) if row else 0
    finally:
        _close(cursor)


def probes(table: str, column: str, kind: LogicalKind) -> tuple[tuple[str, str], ...]:
    """The write statements a probe runs. DDL is absent on purpose: see the module docstring."""
    target = quote_identifier(table, "`")
    quoted_column = quote_identifier(column, "`")
    literal = probe_literal(kind)
    return (
        (f"INSERT INTO {target} ({quoted_column}) VALUES ({literal})", "insert"),
        (f"UPDATE {target} SET {quoted_column} = {literal}", "update"),
        (f"DELETE FROM {target} WHERE {quoted_column} = {literal}", "delete"),
    )


def refusal(error: BaseException) -> str | None:
    """The engine's read-only refusal, recognised by its error number."""
    code = getattr(error, "args", (None,))
    number = code[0] if code else None
    if isinstance(number, int) and number in READ_ONLY_ERRORS:
        return f"the server refused it: {_text(error)}"
    text = _text(error).lower()
    if "read only" in text or "read-only" in text:
        return f"the server refused it: {_text(error)}"
    return None


def _text(error: BaseException) -> str:
    """The driver's message without its traceback."""
    return str(error).strip() or type(error).__name__


def explain(connection: Any, query: str, params: Sequence[object] | None = None) -> tuple[str, ...]:
    """The server's own plan rows for one statement, with its parameters bound."""
    cursor = connection.cursor()
    try:
        if params:
            cursor.execute(f"EXPLAIN {query}", tuple(params))
        else:
            cursor.execute(f"EXPLAIN {query}")
        rows = cursor.fetchall() or []
        lines: list[str] = []
        for row in rows:
            cells = [str(cell) for cell in row]
            lines.append(" | ".join(cells))
        return tuple(lines)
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
    guard_note="MySQL refuses DML inside the read-only transaction with error 1792",
    limit_suffix="LIMIT {count}",
)
