"""A SQLite connector that cannot write, and can prove it.

Three layers keep it read-only, and only the third one is evidence:

1. the file is opened through a `mode=ro` URI, so the engine itself refuses
   writes;
2. `PRAGMA query_only` is switched on, which refuses writes even if the first
   layer were bypassed;
3. `read_only_proof()` runs real INSERT, UPDATE, DELETE, CREATE, DROP and ALTER
   statements and records what the engine answered.

Reading streams: rows come back in bounded batches so a table of millions of rows
costs the memory of one batch, not the memory of the table.
"""

from __future__ import annotations

import sqlite3
import time
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pyarrow as pa

from omni.connectors.base import (
    CONNECTORS,
    ColumnInfo,
    ConnectorError,
    PushdownReport,
    ReadOnlyProof,
    TableInfo,
    WriteAttempt,
)
from omni.connectors.dbapi import (
    LogicalKind,
    LogicalType,
    ValueCoercionError,
    coerce_value,
    fit_decimal,
    infer_from_value,
    refuse_repeated_column_names,
)

# Every statement below is valid for the probe table, so a refusal can only come
# from the read-only guard and never from a malformed statement.
PROBE_TABLE = "omni_probe"
WRITE_STATEMENTS: tuple[tuple[str, str], ...] = (
    ("INSERT INTO {table} (value) VALUES ('omni probe')", "insert"),
    ("UPDATE {table} SET value = 'omni probe' WHERE rowid = 1", "update"),
    ("DELETE FROM {table} WHERE rowid = 1", "delete"),
    ("CREATE TABLE omni_probe_created (value TEXT)", "create"),
    ("ALTER TABLE {table} ADD COLUMN omni_probe_column TEXT", "alter"),
    ("DROP TABLE {table}", "drop"),
)
FORBIDDEN_PREFIXES = (
    "insert",
    "update",
    "delete",
    "create",
    "drop",
    "alter",
    "replace",
    "attach",
    "pragma",
)


def quote_name(name: str) -> str:
    """Quote one SQLite identifier, doubling the quote character inside it.

    A table name is data: it can hold a space, a dot or a quote, because another
    tool made it. Interpolating it unquoted turns one such name into a syntax
    error for the whole database, so it is quoted here and nowhere else.
    """
    text = str(name)
    if not text:
        raise ConnectorError(
            "an identifier is empty",
            code="OMNI-CON-016",
            context={"identifier": name},
        )
    if any(character in text for character in ("\x00", "\n", "\r")):
        raise ConnectorError(
            "an identifier holds a control character",
            code="OMNI-CON-016",
            context={"identifier": text[:80]},
        )
    return f'"{text.replace(chr(34), chr(34) * 2)}"'


def _read_error(action: str, path: Path, error: sqlite3.Error) -> ConnectorError:
    """One SQLite failure, named by what was being read."""
    return ConnectorError(
        f"the database could not be read ({action})",
        code="OMNI-CON-025",
        context={"path": str(path), "reason": type(error).__name__, "detail": str(error)[:200]},
    )


@dataclass(slots=True)
class SqliteConnector:
    """Read a SQLite database without ever writing to it."""

    path: Path
    name: str = "sqlite"
    _connection: sqlite3.Connection | None = field(default=None, init=False, repr=False)

    def __post_init__(self) -> None:
        """Open the file read-only and switch the query-only guard on."""
        self.path = Path(self.path)
        if not self.path.exists():
            raise ConnectorError(
                "the database file does not exist",
                code="OMNI-CON-013",
                context={"path": str(self.path)},
            )
        try:
            self._connection = sqlite3.connect(f"file:{self.path}?mode=ro", uri=True)
            self.connection.execute("PRAGMA query_only = ON")
        except sqlite3.Error as exc:
            raise ConnectorError(
                "the database could not be opened read-only",
                code="OMNI-CON-014",
                context={"path": str(self.path), "reason": str(exc)},
            ) from exc
        if not self.query_only:
            raise ConnectorError(
                "the query-only guard did not take effect",
                code="OMNI-CON-015",
                context={"path": str(self.path)},
            )

    @property
    def connection(self) -> sqlite3.Connection:
        """The open read-only connection."""
        if self._connection is None:  # pragma: no cover - set in __post_init__
            raise ConnectorError("the connector is not open", code="OMNI-CON-020")
        return self._connection

    @property
    def query_only(self) -> bool:
        """Whether the engine reports the query-only guard as on."""
        row = self.connection.execute("PRAGMA query_only").fetchone()
        return bool(row and row[0] == 1)

    def close(self) -> None:
        """Close the connection."""
        if self._connection is not None:
            self._connection.close()

    def __enter__(self) -> SqliteConnector:
        """Use the connector as a context manager."""
        return self

    def __exit__(self, *exc_info: object) -> None:
        """Close the connection on the way out."""
        self.close()

    def tables(self, *, count_rows: bool = True) -> tuple[TableInfo, ...]:
        """Every table, its columns, and its row count when asked for."""
        try:
            return self._tables(count_rows=count_rows)
        except sqlite3.Error as exc:  # a file that is not a database, a corrupt one
            raise ConnectorError(
                "the database could not be read",
                code="OMNI-CON-025",
                context={"path": str(self.path), "reason": type(exc).__name__},
            ) from exc

    def _tables(self, *, count_rows: bool) -> tuple[TableInfo, ...]:
        """The read itself; ``tables`` turns a SQLite error into a refusal."""
        names = [
            row[0]
            for row in self.connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' "
                "AND name NOT LIKE 'sqlite_%' ORDER BY name"
            )
        ]
        tables: list[TableInfo] = []
        for name in names:
            # The pragma is a table-valued function, so the name travels as a
            # parameter and no quoting question arises at all.
            columns = tuple(
                ColumnInfo(
                    name=str(info[1]),
                    type_name=str(info[2] or ""),
                    nullable=not bool(info[3]),
                )
                for info in self.connection.execute(
                    "SELECT * FROM pragma_table_info(?)", (str(name),)
                )
            )
            rows = None
            if count_rows:
                rows = int(
                    self.connection.execute(
                        f"SELECT COUNT(*) FROM {quote_name(str(name))}"
                    ).fetchone()[0]
                )
            tables.append(TableInfo(name=str(name), columns=columns, row_count=rows))
        return tuple(tables)

    def _assert_select(self, query: str) -> None:
        """Refuse anything that is not a single read statement."""
        stripped = query.strip().rstrip(";")
        if ";" in stripped:
            raise ConnectorError(
                "only one statement may be sent at a time",
                code="OMNI-CON-016",
                context={"query": query[:200]},
            )
        first = stripped.split(None, 1)[0].lower() if stripped else ""
        if first not in {"select", "with", "explain"}:
            raise ConnectorError(
                "only read statements are accepted",
                code="OMNI-CON-017",
                context={"query": query[:200], "first_word": first},
            )

    def batches(self, query: str, *, batch_size: int = 50_000) -> Iterator[pa.RecordBatch]:
        """Yield the result in bounded batches, with one type per column.

        SQLite types a value, not a column: the same column can hold an integer in
        one row and text in the next, and a driver hands back whatever is stored.
        Left to pyarrow, that is either a raw ``ArrowInvalid`` inside one batch or
        a column whose type changes from one batch to the next. So the first value
        a column shows decides its type, exactly as the DB-API connector does, and
        a later value that does not fit is refused by name instead of being
        converted.
        """
        self._assert_select(query)
        if batch_size <= 0:
            raise ConnectorError(
                "the batch size must be positive",
                code="OMNI-CON-018",
                context={"batch_size": batch_size},
            )
        try:
            cursor = self.connection.execute(query)
            names = [str(description[0]) for description in cursor.description or ()]
            refuse_repeated_column_names(names)
        except sqlite3.Error as exc:
            raise _read_error("the statement was refused", self.path, exc) from exc
        pinned: dict[int, LogicalType] = {}
        while True:
            try:
                rows = cursor.fetchmany(batch_size)
            except sqlite3.Error as exc:
                raise _read_error("the result could not be read", self.path, exc) from exc
            if not rows:
                break
            columns = list(zip(*rows, strict=False))
            arrays: list[pa.Array] = []
            for index, name in enumerate(names):
                values = list(columns[index])
                logical = pinned.get(index)
                if logical is None or logical.kind is LogicalKind.NULL:
                    sample = next((value for value in values if value is not None), None)
                    logical = infer_from_value(sample) or logical or LogicalType(LogicalKind.NULL)
                if logical.kind is LogicalKind.DECIMAL and (
                    logical.precision is None or logical.scale is None
                ):
                    logical = fit_decimal(values, column=name, engine="sqlite")
                pinned.setdefault(index, logical)
                try:
                    coerced = [
                        coerce_value(value, logical, column=name, engine="sqlite")
                        for value in values
                    ]
                except ValueCoercionError as exc:
                    raise ConnectorError(
                        f"العمود «{name}» فيه أنواع مختلطة: أول قيمة كانت "
                        f"{logical.kind.value} والقيمة اللي بعده "
                        f"{exc.context.get('type', '؟')}. اعمله CAST في الاستعلام "
                        f"(مثل CAST({name} AS TEXT)) أو استورده كنص.",
                        code="OMNI-CON-034",
                        context={
                            **exc.context,
                            "column": name,
                            "first_kind": str(logical.kind),
                            "hint_ar": "اعمله CAST في الاستعلام أو استورده كنص",
                        },
                    ) from exc
                arrays.append(pa.array(coerced, type=logical.arrow()))
            yield pa.RecordBatch.from_arrays(arrays, names=names)

    def count(self, query: str) -> int:
        """Count the rows a query returns, without materialising them."""
        self._assert_select(query)
        try:
            row = self.connection.execute(f"SELECT COUNT(*) FROM ({query})").fetchone()
        except sqlite3.Error as exc:
            raise _read_error("the count was refused", self.path, exc) from exc
        return int(row[0])

    def pushdown(self, table: str, where: str, *, column: str) -> PushdownReport:
        """Measure how much filtering the database did itself.

        ``rows_in_source`` is the table's own count and ``rows_delivered`` is what
        comes back through the connector, so the difference is the work the
        database did instead of the caller.
        """
        target = quote_name(table)
        try:
            rows_in_source = int(
                self.connection.execute(f"SELECT COUNT(*) FROM {target}").fetchone()[0]
            )
            query = f"SELECT * FROM {target} WHERE {where}"
            rows_delivered = self.count(query)
            plan = tuple(
                str(row[3]) for row in self.connection.execute(f"EXPLAIN QUERY PLAN {query}")
            )
        except sqlite3.Error as exc:
            raise _read_error("the pushdown measurement was refused", self.path, exc) from exc
        if not any("SEARCH" in line or "USING" in line for line in plan) and column:
            plan = (*plan, f"no index reported for {column}")
        return PushdownReport(
            table=table,
            filter_expression=where,
            rows_in_source=rows_in_source,
            rows_delivered=rows_delivered,
            plan=plan,
        )

    def stream_totals(self, query: str, *, batch_size: int = 50_000) -> dict[str, Any]:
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
            "batch_size": batch_size,
            "largest_batch_bytes": largest,
            "seconds": round(time.perf_counter() - started, 3),
        }

    def read_only_proof(self, table: str | None = None) -> ReadOnlyProof:
        """Try every kind of write for real and record the refusal."""
        target = table
        if target is None:
            tables = self.tables(count_rows=False)
            names = {info.name for info in tables}
            if PROBE_TABLE in names:
                target = PROBE_TABLE
            elif not tables:
                raise ConnectorError(
                    "there is no table to attempt a write against",
                    code="OMNI-CON-019",
                    context={"path": str(self.path)},
                )
            else:
                target = tables[0].name
        attempts: list[WriteAttempt] = []
        quoted = quote_name(target)
        for statement, kind in WRITE_STATEMENTS:
            sql = statement.format(table=quoted)
            try:
                self.connection.execute(sql)
            except sqlite3.Error as exc:
                attempts.append(
                    WriteAttempt(statement=sql, kind=kind, refused=True, error=str(exc))
                )
            else:  # pragma: no cover - a write that succeeded is a hard failure
                self.connection.rollback()
                attempts.append(
                    WriteAttempt(
                        statement=sql, kind=kind, refused=False, error="the write was accepted"
                    )
                )
        return ReadOnlyProof(connector=f"sqlite:{self.path.name}", attempts=tuple(attempts))


@CONNECTORS.register("sqlite")
def _sqlite_factory(path: str | Path) -> SqliteConnector:
    """Build a SQLite connector by path."""
    return SqliteConnector(Path(path))
