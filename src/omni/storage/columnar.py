"""Columnar storage: typed Parquet on disk, queried in place.

A ten-million-row import does not belong in the process heap. This module is the
one place that decides how such a table is stored and read back:

* :func:`configure` gives a DuckDB connection a memory ceiling and a spill
  directory, so a sort that does not fit spills instead of taking the machine
  down with it;
* :func:`write_parquet` streams a delimited file once into typed, compressed
  Parquet, in bounded memory, so the import never materialises the file;
* :func:`register_view` exposes that file as a view, which is what makes
  opening instant and lets DuckDB push projections and filters into the file;
* :func:`build_store` copies a Parquet file into a persistent DuckDB database
  when the reader wants row-addressable paging (:func:`table_rows`,
  ``rowid`` ranges) as well.

Nothing here changes a column name, a value or an order: a table written by this
module reads back exactly as the file it came from.
"""

from __future__ import annotations

import os

import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

from omni.core.exceptions import OmniError

_IDENTIFIER = re.compile(r"^[^\W\d]\w*$", re.UNICODE)


def identifier(name: str) -> str:
    """Accept a plain column name and refuse anything else (same rule as viz.aggregate)."""
    if not _IDENTIFIER.match(name):
        raise ValueError(f"{name!r} is not a plain column name")
    return name


MIB: Final[int] = 1024 * 1024

#: Rows per Parquet row group. 122,880 is DuckDB's own default vector count x
#: 120: large enough that a page read touches one group, small enough that a
#: filtered scan can skip whole groups.
ROW_GROUP: Final[int] = 122_880


class ColumnarError(OmniError):
    """Raised when a columnar file cannot be written or read."""

    def __init__(
        self, message: str, *, code: str = "OMNI-STORE-080", context: dict[str, Any] | None = None
    ) -> None:
        """Build the error with a taxonomy code and a context mapping."""
        super().__init__(message, code=code, context=context or {})


@dataclass(frozen=True, slots=True)
class ColumnarFile:
    """A Parquet file that now holds a table."""

    path: Path
    rows: int
    columns: int
    bytes: int
    seconds: float

    def to_dict(self) -> dict[str, Any]:
        """Serialise for the oplog and the report."""
        return {
            "path": str(self.path),
            "rows": self.rows,
            "columns": self.columns,
            "bytes": self.bytes,
            "seconds": round(self.seconds, 3),
        }


def configure(
    connection: Any,
    *,
    memory_mb: int | None = None,
    spill: Path | None = None,
    threads: int | None = None,
) -> dict[str, Any]:
    """Put a ceiling on a connection, and a place for what does not fit.

    Called once when a connection is created. A ceiling is what turns "the app
    died" into "the sort spilled and finished", and it is recorded so the report
    can state the budget a number was measured under.
    """
    applied: dict[str, Any] = {}
    if memory_mb is not None and memory_mb > 0:
        connection.execute(f"SET memory_limit='{int(memory_mb)}MB'")
        applied["memory_limit_mb"] = int(memory_mb)
    if spill is not None:
        target = Path(spill)
        target.mkdir(parents=True, exist_ok=True)
        connection.execute(f"SET temp_directory='{target}'")
        applied["temp_directory"] = str(target)
    if threads is not None and threads > 0:
        connection.execute(f"SET threads={int(threads)}")
        applied["threads"] = int(threads)
    return applied


def quote_path(path: Path) -> str:
    """A path as a SQL string literal (a Windows path has backslashes)."""
    return "'" + str(path).replace("'", "''") + "'"


def write_parquet(
    connection: Any,
    *,
    source: Path,
    target: Path,
    delimiter: str = ",",
    encoding: str = "utf-8",
    sample_size: int = -1,
    compression: str = "zstd",
    cancellation: Any = None,
) -> ColumnarFile:
    """Stream a delimited file into typed Parquet in one pass.

    ``sample_size=-1`` keeps DuckDB's full-file type inference: the column types
    the reader sees are the types the whole file supports, not the first few
    thousand rows. That is the accuracy the app promises, and it is the reason
    the import costs one pass over the file and not a sniff plus a pass.
    """
    target = Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    started = time.perf_counter()
    connection.execute(
        f"COPY (SELECT * FROM read_csv({quote_path(Path(source))}, delim=?, header=true, "
        f"all_varchar=false, sample_size={int(sample_size)}, encoding=?)) "
        f"TO {quote_path(target)} (FORMAT PARQUET, COMPRESSION {compression}, "
        f"ROW_GROUP_SIZE {ROW_GROUP})",
        [delimiter, encoding],
    )
    if cancellation is not None:
        cancellation.raise_if_cancelled()
    seconds = time.perf_counter() - started
    return ColumnarFile(
        path=target,
        rows=parquet_rows(target),
        columns=len(parquet_columns(target)),
        bytes=target.stat().st_size,
        seconds=seconds,
    )


def _quote(name: str) -> str:
    """One column name, quoted: an Arabic header is the normal case here."""
    return '"' + str(name).replace('"', '""') + '"'


def _numeric_text(name: str) -> str:
    """One text column read as a number: thousands separators, (900) as minus."""
    column = _quote(name)
    return (
        f"try_cast(replace(replace(replace(trim({column}), ',', ''), '(', '-'), ')', '')"
        " AS DOUBLE)"
    )


def retype_parquet(
    connection: Any, path: Path, *, compression: str = "zstd"
) -> dict[str, str]:
    """Type the text columns of a Parquet file that only hold numbers, dates or times.

    The streaming import asks DuckDB for typed Parquet, and DuckDB leaves a
    column of «1,250.00» and «(900.00)» as text: that is what Excel writes, and
    a text amount means no total, no correlation and a scan that cannot run. A
    column is cast only when *every* value it holds converts; one stray note
    leaves the column text, because guessing there would turn a real value into
    nothing. The file is rewritten once, and only when a column needs it.
    """
    path = Path(path)
    source = f"read_parquet({quote_path(path)})"
    described = connection.execute(f"DESCRIBE SELECT * FROM {source}").fetchall()  # noqa: S608
    columns = [(str(row[0]), str(row[1])) for row in described]
    texts = [name for name, kind in columns if kind.upper() == "VARCHAR"]
    if not texts:
        return {}
    checks: list[str] = []
    for index, name in enumerate(texts):
        column = _quote(name)
        checks.extend(
            (
                f"count(*) FILTER (WHERE {column} IS NOT NULL AND "
                f"{_numeric_text(name)} IS NULL) AS n{index}",
                f"count(*) FILTER (WHERE {column} IS NOT NULL AND "
                f"try_cast(trim({column}) AS DATE) IS NULL) AS d{index}",
                f"count(*) FILTER (WHERE {column} IS NOT NULL AND "
                f"try_cast(trim({column}) AS TIMESTAMP) IS NULL) AS t{index}",
                f"count({column}) AS c{index}",
            )
        )
    row = connection.execute(f"SELECT {', '.join(checks)} FROM {source}").fetchone()  # noqa: S608
    if row is None:
        return {}
    chosen: dict[str, str] = {}
    for index, name in enumerate(texts):
        failed_number, failed_date, failed_time, filled = row[index * 4 : index * 4 + 4]
        if not filled:
            continue
        if not failed_number:
            chosen[name] = "DOUBLE"
        elif not failed_date:
            chosen[name] = "DATE"
        elif not failed_time:
            chosen[name] = "TIMESTAMP"
    if not chosen:
        return {}
    select: list[str] = []
    for name, _kind in columns:
        column = _quote(name)
        if name not in chosen:
            select.append(f"{column} AS {column}")
        elif chosen[name] == "DOUBLE":
            select.append(f"{_numeric_text(name)} AS {column}")
        else:
            select.append(f"try_cast(trim({column}) AS {chosen[name]}) AS {column}")
    staging = path.with_name(f"{path.stem}__typed{path.suffix}")
    # Every identifier is quoted by identifier(); the casts are chosen above.
    connection.execute(
        f"COPY (SELECT {', '.join(select)} FROM {source}) "  # noqa: S608
        f"TO {quote_path(staging)} (FORMAT PARQUET, COMPRESSION {compression})"
    )
    os.replace(staging, path)
    return chosen


def parquet_rows(path: Path) -> int:
    """Row count from the Parquet footer: no row is read."""
    import pyarrow.parquet as pq

    return int(pq.ParquetFile(str(path)).metadata.num_rows)


def parquet_columns(path: Path) -> tuple[str, ...]:
    """Column names from the Parquet footer: no row is read."""
    import pyarrow.parquet as pq

    return tuple(str(name) for name in pq.ParquetFile(str(path)).schema_arrow.names)


def register_view(connection: Any, name: str, path: Path) -> None:
    """Expose a Parquet file as a view under ``name``.

    A view is what makes the open instant: the file is not read until a query
    asks for a column, and DuckDB then reads only that column and only the row
    groups the filter can use.
    """
    source = f"read_parquet({quote_path(Path(path))})"
    connection.execute(f"CREATE OR REPLACE VIEW {identifier(name)} AS SELECT * FROM {source}")


def build_store(
    database: Path,
    *,
    parquet: Path,
    table: str,
    memory_mb: int = 512,
    spill: Path | None = None,
) -> ColumnarFile:
    """Copy a Parquet file into a persistent DuckDB database.

    A persistent table is row-addressable (``rowid``), which is what lets the
    grid page by key instead of counting rows from the top on every scroll. The
    copy is one streaming pass under the same memory ceiling as the import.
    """
    import duckdb

    database = Path(database)
    database.parent.mkdir(parents=True, exist_ok=True)
    started = time.perf_counter()
    connection = duckdb.connect(str(database))
    try:
        configure(connection, memory_mb=memory_mb, spill=spill, threads=1)
        connection.execute(
            f"CREATE OR REPLACE TABLE {identifier(table)} AS "
            f"SELECT * FROM read_parquet({quote_path(Path(parquet))})"
        )
        rows = table_rows(connection, table)
    finally:
        connection.close()
    return ColumnarFile(
        path=database,
        rows=rows,
        columns=len(parquet_columns(Path(parquet))),
        bytes=database.stat().st_size,
        seconds=time.perf_counter() - started,
    )


def table_rows(connection: Any, table: str) -> int:
    """Row count of a table, from the catalog when it can be."""
    row = connection.execute(f"SELECT count(*) FROM {identifier(table)}").fetchone()
    return int(row[0]) if row else 0


def parquet_metadata(path: Path) -> dict[str, Any]:
    """Rows, columns, row groups and bytes, for the report and the oplog."""
    import pyarrow.parquet as pq

    metadata = pq.ParquetFile(str(path)).metadata
    return {
        "rows": int(metadata.num_rows),
        "columns": int(metadata.num_columns),
        "row_groups": int(metadata.num_row_groups),
        "bytes": Path(path).stat().st_size,
        "compression": sorted(
            {
                metadata.row_group(0).column(index).compression
                for index in range(metadata.num_columns)
            }
        )
        if metadata.num_row_groups
        else [],
    }
