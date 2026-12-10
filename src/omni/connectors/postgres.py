"""PostgreSQL: a read-only session the server enforces, and the refusal it gives.

PostgreSQL has a real read-only transaction, so this connector does not have to
be trusted: it sets `default_transaction_read_only`, reads the setting back, and
then asks the server to accept an INSERT, an UPDATE, a DELETE, a CREATE, an
ALTER and a DROP. Every one comes back with SQLSTATE `25006`
(`read_only_sql_transaction`), and that code is what
:meth:`~omni.connectors.dbapi.DbapiConnector.read_only_proof` records.

Reading streams: a named server-side cursor means the server holds the result and
sends it in `fetchmany` chunks, so a 40-million-row table costs one batch here.
"""

from __future__ import annotations

import contextlib
import itertools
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

ENGINE: Final[str] = "postgres"
SPEC: Final[DriverSpec] = DriverSpec(
    engine=ENGINE,
    modules=("psycopg", "psycopg2"),
    install="pip install psycopg[binary]",
    paramstyle="pyformat",
)
READ_ONLY_SQL: Final[str] = "SET SESSION CHARACTERISTICS AS TRANSACTION READ ONLY"
READ_BACK_SQL: Final[str] = "SHOW default_transaction_read_only"
READ_ONLY_SQLSTATE: Final[str] = "25006"
CURSOR_COUNTER: Final[itertools.count[int]] = itertools.count(1)

#: PostgreSQL's own type OIDs, for the drivers that report a code instead of a name.
OID_RULES: Final[dict[str, LogicalType]] = {
    "16": LogicalType(LogicalKind.BOOLEAN),
    "20": LogicalType(LogicalKind.INTEGER),
    "21": LogicalType(LogicalKind.INTEGER),
    "23": LogicalType(LogicalKind.INTEGER),
    "26": LogicalType(LogicalKind.INTEGER),
    "17": LogicalType(LogicalKind.BINARY),
    "25": LogicalType(LogicalKind.TEXT),
    "1042": LogicalType(LogicalKind.TEXT),
    "1043": LogicalType(LogicalKind.TEXT),
    "114": LogicalType(LogicalKind.JSON),
    "3802": LogicalType(LogicalKind.JSON),
    "700": LogicalType(LogicalKind.FLOAT),
    "701": LogicalType(LogicalKind.FLOAT),
    "790": LogicalType(LogicalKind.DECIMAL, 19, 2),
    "1700": LogicalType(LogicalKind.DECIMAL),
    "1082": LogicalType(LogicalKind.DATE),
    "1083": LogicalType(LogicalKind.TIME),
    "1266": LogicalType(LogicalKind.TIME),
    "1114": LogicalType(LogicalKind.TIMESTAMP),
    "1184": LogicalType(LogicalKind.TIMESTAMP_TZ),
    "1186": LogicalType(LogicalKind.DURATION),
    "2950": LogicalType(LogicalKind.TEXT),
}

TYPE_RULES: Final[dict[str, LogicalType]] = {
    **OID_RULES,
    "BOOL": LogicalType(LogicalKind.BOOLEAN),
    "BOOLEAN": LogicalType(LogicalKind.BOOLEAN),
    "INT2": LogicalType(LogicalKind.INTEGER),
    "INT4": LogicalType(LogicalKind.INTEGER),
    "INT8": LogicalType(LogicalKind.INTEGER),
    "SMALLINT": LogicalType(LogicalKind.INTEGER),
    "INTEGER": LogicalType(LogicalKind.INTEGER),
    "BIGINT": LogicalType(LogicalKind.INTEGER),
    "SERIAL": LogicalType(LogicalKind.INTEGER),
    "BIGSERIAL": LogicalType(LogicalKind.INTEGER),
    "NUMERIC": LogicalType(LogicalKind.DECIMAL),
    "DECIMAL": LogicalType(LogicalKind.DECIMAL),
    "MONEY": LogicalType(LogicalKind.DECIMAL, 19, 2),
    "REAL": LogicalType(LogicalKind.FLOAT),
    "FLOAT4": LogicalType(LogicalKind.FLOAT),
    "DOUBLE PRECISION": LogicalType(LogicalKind.FLOAT),
    "FLOAT8": LogicalType(LogicalKind.FLOAT),
    "TEXT": LogicalType(LogicalKind.TEXT),
    "VARCHAR": LogicalType(LogicalKind.TEXT),
    "CHARACTER VARYING": LogicalType(LogicalKind.TEXT),
    "CHAR": LogicalType(LogicalKind.TEXT),
    "CHARACTER": LogicalType(LogicalKind.TEXT),
    "BPCHAR": LogicalType(LogicalKind.TEXT),
    "NAME": LogicalType(LogicalKind.TEXT),
    "UUID": LogicalType(LogicalKind.TEXT),
    "JSON": LogicalType(LogicalKind.JSON),
    "JSONB": LogicalType(LogicalKind.JSON),
    "DATE": LogicalType(LogicalKind.DATE),
    "TIME": LogicalType(LogicalKind.TIME),
    "TIME WITHOUT TIME ZONE": LogicalType(LogicalKind.TIME),
    "TIME WITH TIME ZONE": LogicalType(LogicalKind.TIME),
    "TIMETZ": LogicalType(LogicalKind.TIME),
    "INTERVAL": LogicalType(LogicalKind.DURATION),
    "TIMESTAMP": LogicalType(LogicalKind.TIMESTAMP),
    "TIMESTAMP WITHOUT TIME ZONE": LogicalType(LogicalKind.TIMESTAMP),
    "TIMESTAMP WITH TIME ZONE": LogicalType(LogicalKind.TIMESTAMP_TZ),
    "TIMESTAMPTZ": LogicalType(LogicalKind.TIMESTAMP_TZ),
    "BYTEA": LogicalType(LogicalKind.BINARY),
}

TYPES: Final[TypeMap] = TypeMap(engine=ENGINE, rules=TYPE_RULES)


def connect(profile: ConnectionProfile, driver: Any, password: str | None) -> Any:
    """Open a psycopg connection with the profile's settings and no credential in a URL."""
    kwargs: dict[str, Any] = {
        "host": profile.host,
        "dbname": profile.database,
        "user": profile.user or None,
        "connect_timeout": connect_timeout(profile, 10),
    }
    if profile.effective_port is not None:
        kwargs["port"] = profile.effective_port
    for key, value in profile.options.items():
        if key in {"connect_timeout", "password"}:
            continue
        kwargs[key] = value
    if password is not None:
        kwargs["password"] = password
    connection = driver.connect(**kwargs)
    _set_attribute(connection, "autocommit", False)
    return connection


def _set_attribute(target: Any, name: str, value: Any) -> None:
    """Set an attribute when the driver exposes it, and ignore it when it does not."""
    if hasattr(target, name):
        with contextlib.suppress(Exception):
            setattr(target, name, value)


def _apply_read_only(connection: Any) -> None:
    """Set the session's read-only default so it survives a rollback.

    ``SET SESSION CHARACTERISTICS AS TRANSACTION READ ONLY`` is itself part of a
    transaction. Run inside the transaction the driver already opened, it is
    rolled back by the very rollback a probe performs, and the session is
    read-write again - measured on PostgreSQL 16.2: the setting reads back as
    ``on`` immediately, and as ``off`` after one rollback. So it is applied with
    the connection in autocommit mode, where it is its own committed statement.
    """
    previous = getattr(connection, "autocommit", None)
    if previous is not None:
        connection.autocommit = True
    try:
        cursor = connection.cursor()
        try:
            cursor.execute(READ_ONLY_SQL)
        finally:
            _close(cursor)
    finally:
        if previous is not None:
            connection.autocommit = previous


def guard(connection: Any) -> tuple[str, ...]:
    """Put the session in read-only mode and read the setting back from the server."""
    _apply_read_only(connection)
    cursor = connection.cursor()
    try:
        cursor.execute(READ_BACK_SQL)
        row = cursor.fetchone()
    finally:
        _close(cursor)
    value = str(row[0]).strip().lower() if row else ""
    if value not in {"on", "true", "1", "t"}:
        raise ConnectorError(
            "the server did not accept the read-only session setting",
            code="OMNI-CON-061",
            context={"engine": ENGINE, "reported": value},
        )
    return ("default_transaction_read_only=on (read back from the server)",)


def rearm(connection: Any) -> None:
    """Set the read-only default again after a rollback ended the transaction."""
    _apply_read_only(connection)


def _close(cursor: Any) -> None:
    """Close a cursor, ignoring a driver that already closed it."""
    with contextlib.suppress(Exception):
        cursor.close()


def open_cursor(connection: Any, batch_size: int, driver: Any) -> Any:
    """Open a named server-side cursor so the server streams the result."""
    del driver
    name = f"omni_stream_{next(CURSOR_COUNTER)}"
    try:
        cursor = connection.cursor(name=name)
    except TypeError:  # a driver without named cursors still streams by fetchmany
        cursor = connection.cursor()
    _set_attribute(cursor, "itersize", batch_size)
    return cursor


def introspect(connection: Any, request: IntrospectRequest) -> tuple[TableInfo, ...]:
    """Read tables and columns from ``information_schema``, filtered by schema."""
    tables_sql = (
        "SELECT table_schema, table_name FROM information_schema.tables "
        "WHERE table_type = 'BASE TABLE' "
        "AND table_schema NOT IN ('pg_catalog', 'information_schema')"
    )
    params: tuple[object, ...] = ()
    if request.schema:
        tables_sql += " AND table_schema = %s"
        params = (request.schema,)
    tables_sql += " ORDER BY table_schema, table_name"
    cursor = connection.cursor()
    try:
        cursor.execute(tables_sql, params) if params else cursor.execute(tables_sql)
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
    """The columns of one table, in ordinal order."""
    sql = (
        "SELECT column_name, data_type, numeric_precision, numeric_scale, is_nullable "
        "FROM information_schema.columns WHERE table_schema = %s AND table_name = %s "
        "ORDER BY ordinal_position"
    )
    cursor = connection.cursor()
    try:
        cursor.execute(sql, (schema, table))
        rows = cursor.fetchall() or []
        result: list[ColumnInfo] = []
        for name, data_type, precision, scale, nullable in rows:
            type_name = str(data_type)
            if precision is not None and str(data_type).upper() in {"NUMERIC", "DECIMAL"}:
                type_name = f"{data_type}({precision},{scale if scale is not None else 0})"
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
        cursor.execute(f"SELECT COUNT(*) FROM {quote_identifier(f'{schema}.{table}')}")
        row = cursor.fetchone()
        return int(row[0]) if row else 0
    finally:
        _close(cursor)


def probes(table: str, column: str, kind: LogicalKind) -> tuple[tuple[str, str], ...]:
    """The write statements a probe runs, and the kind of each.

    PostgreSQL rolls DDL back with the transaction, so the create, alter and drop
    probes are safe here: nothing can survive the rollback that follows them.
    """
    target = quote_identifier(table)
    quoted_column = quote_identifier(column)
    literal = probe_literal(kind)
    created = quote_identifier(f"omni_probe_created_{_suffix()}")
    return (
        (f"INSERT INTO {target} ({quoted_column}) VALUES ({literal})", "insert"),
        (f"UPDATE {target} SET {quoted_column} = {literal}", "update"),
        (f"DELETE FROM {target} WHERE {quoted_column} = {literal}", "delete"),
        (f"CREATE TABLE {created} (value text)", "create"),
        (f"ALTER TABLE {target} ADD COLUMN omni_probe_column_{_suffix()} text", "alter"),
        (f"DROP TABLE {target}", "drop"),
    )


def _suffix() -> str:
    """A short unique tail so a probe object can never collide with a real one."""
    import secrets  # noqa: PLC0415 - only the probe path needs randomness

    return secrets.token_hex(4)


def refusal(error: BaseException) -> str | None:
    """The engine's read-only refusal, recognised by SQLSTATE 25006."""
    code = str(getattr(error, "pgcode", "") or getattr(error, "sqlstate", "") or "")
    if code == READ_ONLY_SQLSTATE:
        return f"the server refused it: {_text(error)}"
    text = _text(error).lower()
    if "read-only transaction" in text or "read only transaction" in text:
        return f"the server refused it: {_text(error)}"
    return None


def _text(error: BaseException) -> str:
    """The driver's message without its traceback."""
    return str(error).strip() or type(error).__name__


def explain(connection: Any, query: str, params: Sequence[object] | None = None) -> tuple[str, ...]:
    """The server's own plan lines for one statement.

    The parameters travel with the statement: ``EXPLAIN`` of a statement whose
    placeholder was never bound is a syntax error, not a plan.
    """
    cursor = connection.cursor()
    try:
        if params:
            cursor.execute(f"EXPLAIN (FORMAT TEXT) {query}", tuple(params))
        else:
            cursor.execute(f"EXPLAIN (FORMAT TEXT) {query}")
        rows = cursor.fetchall() or []
        return tuple(str(row[0]).strip() for row in rows if row)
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
    guard_note="PostgreSQL refuses every write inside the read-only session with SQLSTATE 25006",
)
