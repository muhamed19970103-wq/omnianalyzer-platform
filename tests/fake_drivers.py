"""A fake DB-API driver that answers like a server, so the connectors can be tested.

No server runs in the test environment, and a connector that has never spoken to
anything is not a connector. This module supplies the smallest thing that behaves
like one: a connection, a cursor with a real ``description``, ``fetchmany`` that
hands rows back in chunks, a catalogue the introspection queries can read, and a
server that refuses writes the way each engine refuses them.

Anything the connector sends that this fake does not recognise raises, so a new
statement in a connector fails the test that drives it instead of passing quietly.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Any

Result = tuple[list["FakeColumn"], list[tuple[Any, ...]]]


class FakeError(Exception):
    """The error shape a driver raises, carrying the codes each engine uses."""

    def __init__(
        self,
        message: str,
        *,
        pgcode: str = "",
        number: int | None = None,
        ora: str = "",
    ) -> None:
        """Build an error with whichever code shape the engine needs."""
        if ora:
            super().__init__(f"{ora}: {message}")
        elif number is not None:
            super().__init__(number, message)
        else:
            super().__init__(message)
        self.pgcode = pgcode
        self.sqlstate = pgcode
        self.number = number


@dataclass(slots=True)
class FakeColumn:
    """One column of a fake table, or of a fake result set.

    ``type_code`` is what a driver puts in ``cursor.description`` and ``type_name``
    is what the catalogue reports; the two are different on every engine.
    """

    name: str
    type_code: object
    values: list[Any] = field(default_factory=list)
    precision: int | None = None
    scale: int | None = None
    type_name: str = ""


@dataclass(slots=True)
class FakeTable:
    """One table the fake catalogue knows about."""

    name: str
    columns: list[FakeColumn]
    schema: str = "public"


@dataclass(slots=True)
class FakeServer:
    """The state a fake connection reads and refuses against."""

    engine: str
    tables: list[FakeTable] = field(default_factory=list)
    read_only: bool = True
    permission_denied: bool = False
    readback: str = "on"
    plan: tuple[str, ...] = ("Seq Scan on transactions  (cost=0.00..1.00 rows=1 width=8)",)
    accepted_writes: list[str] = field(default_factory=list)
    unsupported: list[str] = field(default_factory=list)

    def refusal(self) -> FakeError:
        """The error this engine raises for a write in a read-only session."""
        if self.engine == "postgres":
            return FakeError("cannot execute INSERT in a read-only transaction", pgcode="25006")
        if self.engine == "mysql":
            return FakeError("Cannot execute statement in a READ ONLY transaction", number=1792)
        if self.engine == "oracle":
            return FakeError(
                "may not perform insert/delete/update inside a read only transaction",
                ora="ORA-01456",
            )
        return FakeError("The statement was refused for another reason")

    def permission_error(self) -> FakeError:
        """The error SQL Server raises when the login may not write."""
        return FakeError("The INSERT permission was denied on the object", number=229)

    def write_refused(self, statement: str) -> FakeError | None:
        """Whether a write is refused here, and with which error."""
        if self.engine == "sqlserver" and self.permission_denied:
            return self.permission_error()
        if self.read_only:
            return self.refusal()
        self.accepted_writes.append(statement)
        return None

    def table_named(self, name: str) -> FakeTable:
        """Find a table by its bare or qualified name."""
        bare = name.replace('"', "").replace("`", "").split(".")[-1]
        for table in self.tables:
            if table.name == bare:
                return table
        raise FakeError(f"the fake server has no table named {name}")

    def respond(self, sql: str, params: Any = None) -> Result:
        """What the server answers for one statement."""
        return respond(self, sql, params)


class FakeCursor:
    """A cursor with a description, ``fetchmany`` and the writes a probe sends."""

    def __init__(self, connection: FakeConnection) -> None:
        """Bind the cursor to its connection."""
        self.connection = connection
        self.description: tuple[tuple[Any, ...], ...] | None = None
        self.arraysize = 1
        self.prefetchrows = 1
        self.itersize = 1
        self.closed = False
        self.name = ""
        self._rows: list[tuple[Any, ...]] = []
        self._position = 0

    def execute(self, sql: str, params: Any = None) -> None:
        """Ask the server what this statement returns, or raise what it refuses."""
        self.connection.statements.append((sql, params))
        columns, rows = respond(self.connection.server, sql, params)
        self.description = (
            tuple(
                (column.name, column.type_code, None, None, column.precision, column.scale, True)
                for column in columns
            )
            if columns
            else None
        )
        self._rows = rows
        self._position = 0

    def fetchmany(self, size: int = 1) -> list[tuple[Any, ...]]:
        """Hand back the next chunk, like a real cursor."""
        chunk = self._rows[self._position : self._position + size]
        self._position += len(chunk)
        return chunk

    def fetchall(self) -> list[tuple[Any, ...]]:
        """Hand back everything that is left."""
        return self.fetchmany(len(self._rows))

    def fetchone(self) -> tuple[Any, ...] | None:
        """Hand back one row."""
        rows = self.fetchmany(1)
        return rows[0] if rows else None

    def close(self) -> None:
        """Close the cursor."""
        self.closed = True


class FakeConnection:
    """A connection whose server decides what each statement returns."""

    def __init__(self, server: FakeServer, *, kwargs: dict[str, Any] | None = None) -> None:
        """Bind the connection to its server and remember how it was opened."""
        self.server = server
        self.kwargs = kwargs or {}
        self.statements: list[tuple[str, Any]] = []
        self.rollbacks = 0
        self.closed = False
        self.autocommit = True
        self.fetch_lobs = True
        self.server_version = "16.4 (fake)"

    def cursor(self, cursor_class: Any = None, **kwargs: Any) -> FakeCursor:
        """Open a cursor; a named cursor records the name it was given."""
        del cursor_class
        cursor = FakeCursor(self)
        cursor.name = str(kwargs.get("name") or "")
        return cursor

    def rollback(self) -> None:
        """Roll back, which every probe ends with."""
        self.rollbacks += 1

    def commit(self) -> None:
        """Commit, which no read-only connector may call."""
        raise AssertionError("a read-only connector called commit()")

    def close(self) -> None:
        """Close the connection."""
        self.closed = True


# ---- what the server answers ------------------------------------------------


def _guard(server: FakeServer, sql: str, _params: Any = None) -> Result | None:
    """Answer the statements that set or read the read-only guard."""
    upper = sql.upper()
    if upper.startswith("SET SESSION CHARACTERISTICS AS TRANSACTION READ ONLY"):
        return [], []
    if upper.startswith("SET SESSION TRANSACTION READ ONLY"):
        return [], []
    if upper.startswith("SET TRANSACTION READ ONLY"):
        return [], []
    if upper.startswith("SHOW DEFAULT_TRANSACTION_READ_ONLY"):
        column = FakeColumn("default_transaction_read_only", str, [server.readback])
        return [column], [(server.readback,)]
    if upper.startswith("SELECT @@SESSION.TRANSACTION_READ_ONLY"):
        return [FakeColumn("transaction_read_only", int, [1])], [(1,)]
    if upper.startswith("SELECT @@TX_READ_ONLY"):
        raise FakeError("Unknown system variable 'tx_read_only'", number=1193)
    return None


def _tables(server: FakeServer, sql: str, params: Any = None) -> Result | None:
    """Answer the two catalogues that list tables."""
    upper = " ".join(sql.upper().split())
    lists_pg = upper.startswith("SELECT TABLE_SCHEMA, TABLE_NAME FROM INFORMATION_SCHEMA")
    lists_sys = upper.startswith("SELECT S.NAME, T.NAME FROM SYS.TABLES")
    lists_oracle = upper.startswith("SELECT OWNER, TABLE_NAME FROM ALL_TABLES")
    if not (lists_pg or lists_sys or lists_oracle):
        return None
    rows = [(table.schema, table.name) for table in server.tables]
    if params:
        rows = [row for row in rows if row[0] == str(params[0])]
    return [
        FakeColumn("first", str, [row[0] for row in rows]),
        FakeColumn("second", str, [row[1] for row in rows]),
    ], rows


def _table_columns(server: FakeServer, name: str, schema: str) -> FakeTable | None:
    """The fake table with this name in this schema, if the server has one."""
    for table in server.tables:
        if table.name == name and table.schema == schema:
            return table
    return None


def _columns_pg(server: FakeServer, sql: str, params: Any = None) -> Result | None:
    """``information_schema.columns`` as PostgreSQL spells it."""
    upper = " ".join(sql.upper().split())
    if not upper.startswith("SELECT COLUMN_NAME, DATA_TYPE, NUMERIC_PRECISION"):
        return None
    schema, name = (str(params[0]), str(params[1])) if params else ("", "")
    table = _table_columns(server, name, schema)
    if table is None:
        return [], []
    rows = [
        (
            column.name,
            column.type_name or str(column.type_code),
            column.precision,
            column.scale,
            "YES",
        )
        for column in table.columns
    ]
    return [FakeColumn("column_name", str, [row[0] for row in rows])], rows


def _columns_mysql(server: FakeServer, sql: str, params: Any = None) -> Result | None:
    """``information_schema.columns`` as MySQL spells it."""
    upper = " ".join(sql.upper().split())
    if not upper.startswith("SELECT COLUMN_NAME, COLUMN_TYPE, DATA_TYPE"):
        return None
    schema, name = (str(params[0]), str(params[1])) if params else ("", "")
    table = _table_columns(server, name, schema)
    if table is None:
        return [], []
    rows = [
        (
            column.name,
            column.type_name or str(column.type_code),
            column.type_name or str(column.type_code),
            column.precision,
            column.scale,
            "YES",
        )
        for column in table.columns
    ]
    return [FakeColumn("column_name", str, [row[0] for row in rows])], rows


def _columns_sys(server: FakeServer, sql: str, params: Any = None) -> Result | None:
    """``sys.columns`` as SQL Server spells it."""
    upper = " ".join(sql.upper().split())
    if not upper.startswith("SELECT C.NAME, TY.NAME, C.PRECISION"):
        return None
    wanted = str(params[0]).split(".") if params else [""]
    table = server.table_named(wanted[-1])
    rows = [
        (
            column.name,
            column.type_name or str(column.type_code),
            column.precision,
            column.scale,
            True,
        )
        for column in table.columns
    ]
    return [FakeColumn("name", str, [row[0] for row in rows])], rows


def _columns_oracle(server: FakeServer, sql: str, params: Any = None) -> Result | None:
    """``all_tab_columns`` as Oracle spells it."""
    upper = " ".join(sql.upper().split())
    if not upper.startswith("SELECT COLUMN_NAME, DATA_TYPE, DATA_PRECISION"):
        return None
    owner, name = (str(params[0]), str(params[1])) if params else ("", "")
    table = _table_columns(server, name, owner)
    if table is None:
        return [], []
    rows = [
        (
            column.name,
            column.type_name or str(column.type_code),
            column.precision,
            column.scale,
            "Y",
        )
        for column in table.columns
    ]
    return [FakeColumn("column_name", str, [row[0] for row in rows])], rows


def _context(server: FakeServer, sql: str, _params: Any = None) -> Result | None:
    """Answer the small statements that say which schema the login is in."""
    upper = " ".join(sql.upper().split())
    if upper.startswith("SELECT DATABASE()"):
        return [FakeColumn("database", str, ["shop"])], [("shop",)]
    if upper.startswith("SELECT SYS_CONTEXT"):
        owner = server.tables[0].schema if server.tables else "SHOP"
        return [FakeColumn("schema", str, [owner])], [(owner,)]
    return None


def _count(server: FakeServer, sql: str, _params: Any = None) -> Result | None:
    """Answer a COUNT(*) by counting what the wrapped statement returns."""
    upper = " ".join(sql.upper().split())
    if not upper.startswith("SELECT COUNT(*)"):
        return None
    if "FROM (" in upper:
        start = upper.index("FROM (") + len("FROM (")
        _columns, rows = respond(server, sql[start : upper.rindex(")")])
        return [FakeColumn("count", int, [len(rows)])], [(len(rows),)]
    table = _table_from(sql, server)
    if table is None:
        return None
    count = len(table.columns[0].values) if table.columns else 0
    return [FakeColumn("count", int, [count])], [(count,)]


def _write(server: FakeServer, sql: str, _params: Any = None) -> Result | None:
    """Refuse a write the way this engine refuses one, or record that it landed."""
    head = sql.strip().split(None, 1)[0].upper()
    if head not in {"INSERT", "UPDATE", "DELETE", "CREATE", "ALTER", "DROP"}:
        return None
    error = server.write_refused(sql)
    if error is not None:
        raise error
    return [], []


def _plan(server: FakeServer, sql: str, _params: Any = None) -> Result | None:
    """Answer the plan queries the four engines use."""
    upper = " ".join(sql.upper().split())
    if upper.startswith("EXPLAIN PLAN FOR"):
        return [], []
    if upper.startswith("SELECT PLAN_TABLE_OUTPUT"):
        return [FakeColumn("plan_table_output", str, list(server.plan))], [
            (line,) for line in server.plan
        ]
    if upper.startswith("EXPLAIN"):
        return [FakeColumn("plan", str, list(server.plan))], [(line,) for line in server.plan]
    if upper.startswith("SET SHOWPLAN_XML"):
        return [], []
    return None


def _projection(sql: str) -> list[str] | None:
    """The column names a SELECT asks for, or None when it asks for everything."""
    upper = sql.upper()
    start = upper.index("SELECT ") + len("SELECT ")
    end = upper.rfind(" FROM ")
    listed = sql[start:end].strip()
    if listed == "*":
        return None
    return [piece.strip().strip('"`') for piece in listed.split(",")]


def _read(server: FakeServer, sql: str, _params: Any = None) -> Result | None:
    """Answer a simple SELECT of one table, and the health query."""
    upper = " ".join(sql.upper().split())
    if upper.startswith("SELECT 1"):
        return [FakeColumn("one", int, [1])], [(1,)]
    if not upper.startswith("SELECT"):
        return None
    table = _table_from(sql, server)
    if table is None:
        return None
    wanted = _projection(sql)
    if wanted is None:
        columns = list(table.columns)
    else:
        by_name = {column.name: column for column in table.columns}
        columns = [by_name[name] for name in wanted if name in by_name]
    rows = list(zip(*(column.values for column in columns), strict=False))
    return columns, rows


HANDLERS: tuple[Callable[[FakeServer, str, Any], Result | None], ...] = (
    _guard,
    _tables,
    _columns_pg,
    _columns_mysql,
    _columns_sys,
    _columns_oracle,
    _context,
    _write,
    _plan,
    _count,
    _read,
)


def respond(server: FakeServer, sql: str, params: Any = None) -> Result:
    """What the fake server answers for one statement."""
    for handler in HANDLERS:
        result = handler(server, sql, params)
        if result is not None:
            return result
    server.unsupported.append(sql)
    raise FakeError(f"the fake server does not implement: {sql}")


def _table_from(sql: str, server: FakeServer) -> FakeTable | None:
    """The table a simple SELECT reads, if the statement names one."""
    upper = sql.upper()
    marker = upper.rfind(" FROM ")
    if marker < 0:
        return None
    tail = sql[marker + len(" FROM ") :].strip()
    for stop in (" WHERE ", " ORDER BY ", " FETCH FIRST", " LIMIT "):
        position = tail.upper().find(stop)
        if position >= 0:
            tail = tail[:position]
    return server.table_named(tail.strip())


class FakeDriver:
    """A module-shaped object a connector can import in place of a real driver."""

    def __init__(
        self,
        engine: str,
        *,
        server: FakeServer | None = None,
        drivers: tuple[str, ...] = ("ODBC Driver 18 for SQL Server",),
    ) -> None:
        """Build a driver for one engine, with a server behind it."""
        self.engine = engine
        self.server = server or FakeServer(engine=engine)
        self.__name__ = {
            "postgres": "psycopg",
            "mysql": "pymysql",
            "sqlserver": "pyodbc",
            "oracle": "oracledb",
        }[engine]
        self.Error = FakeError
        self.cursors = SimpleNamespace(SSCursor=FakeCursor)
        self._odbc_drivers = drivers
        self.connect_calls: list[dict[str, Any]] = []

    def connect(self, *args: Any, **kwargs: Any) -> FakeConnection:
        """Record how the connector opened the connection and return one."""
        self.connect_calls.append({"args": args, **kwargs})
        connection = FakeConnection(self.server, kwargs=kwargs)
        connection.autocommit = kwargs.get("autocommit", False)
        return connection

    def drivers(self) -> list[str]:
        """The ODBC drivers this machine has, for the SQL Server connection string."""
        return list(self._odbc_drivers)
