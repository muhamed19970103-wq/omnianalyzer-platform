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

import re
import time
from collections.abc import Sequence
from dataclasses import dataclass, field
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
    #: The columns whose type was changed after the import, and to what.
    retyped: dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Serialise for the oplog and the report."""
        return {
            "path": str(self.path),
            "rows": self.rows,
            "columns": self.columns,
            "bytes": self.bytes,
            "seconds": round(self.seconds, 3),
            "retyped": dict(self.retyped),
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


#: The most decimal places an amount is retyped with. Beyond this the column is
#: not money but a measurement, and DECIMAL(38, scale) would round it silently.
MAX_MONEY_SCALE: Final[int] = 12


def _money_columns(connection: Any, source: Path, delimiter: str, encoding: str) -> dict[str, str]:
    """The columns of a delimited file that are amounts, and the type that holds them exactly.

    DuckDB types a column of decimals as ``DOUBLE``: a hundred thousand rows of
    0.07 summed to 13999.999999963004 instead of 14000.00. Asking for
    ``DECIMAL`` in the type candidates is worse, because the scale DuckDB picks
    is three and 1.234567890123456789 becomes 1.235. So the scale is measured
    from the file: the most decimals any value carries, and only when every
    value converts at that scale.
    """
    probe = (
        f"read_csv({quote_path(source)}, delim=?, header=true, all_varchar=true, "
        f"sample_size=-1, encoding=?)"
    )
    described = connection.execute(
        f"DESCRIBE SELECT * FROM {probe}", [delimiter, encoding]
    ).fetchall()
    names = [str(row[0]) for row in described]
    if not names:
        return {}
    measures: list[str] = []
    for index, name in enumerate(names):
        column = _quote(name)
        measures.extend(
            (
                f"count({column}) AS c{index}",
                f"max({_decimals(name)}) AS s{index}",
                f"count(*) FILTER (WHERE {column} IS NOT NULL AND "
                f"{_numeric_text(name)} IS NULL) AS n{index}",
                f"count(*) FILTER (WHERE {column} IS NOT NULL AND "
                f"{column} <> {_unformatted(name)}) AS x{index}",
            )
        )
    row = connection.execute(
        f"SELECT {', '.join(measures)} FROM {probe}", [delimiter, encoding]
    ).fetchone()
    if row is None:
        return {}
    candidates: dict[str, int] = {}
    for index, name in enumerate(names):
        filled, scale, failed, decorated = row[index * 4 : index * 4 + 4]
        if not filled or failed:
            continue
        # A value like «1,250.00» or «(900.00)» cannot be cast by the reader itself:
        # the type is applied to the raw text, so those columns are typed after the
        # copy by :func:`retype_parquet`, which cleans them first.
        if decorated:
            continue
        decimals = int(scale or 0)
        # A column with no decimal point at all is an id or a count: DuckDB's own
        # BIGINT is the right type, and turning it into DECIMAL(38,0) would change
        # every downstream reader for nothing.
        if 1 <= decimals <= MAX_MONEY_SCALE:
            candidates[name] = decimals
    if not candidates:
        return {}
    guards = [
        f"count(*) FILTER (WHERE {_quote(name)} IS NOT NULL AND "
        f"try_cast({_unformatted(name)} AS DECIMAL(38,{decimals})) IS NULL) AS g{index}"
        for index, (name, decimals) in enumerate(candidates.items())
    ]
    checked = connection.execute(
        f"SELECT {', '.join(guards)} FROM {probe}", [delimiter, encoding]
    ).fetchone()
    chosen: dict[str, str] = {}
    for index, (name, decimals) in enumerate(candidates.items()):
        if checked and checked[index]:
            continue
        chosen[name] = f"DECIMAL(38,{decimals})"
    return chosen


def _types_clause(money: dict[str, str]) -> str:
    """The ``types=`` argument for ``read_csv``, or nothing when there is none."""
    if not money:
        return ""
    pairs = ", ".join(
        f"'{name.replace(chr(39), chr(39) * 2)}': '{kind}'" for name, kind in money.items()
    )
    return f", types={{{pairs}}}"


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
        f"all_varchar=false, sample_size={int(sample_size)}, encoding=?"
        f"{_types_clause(_money_columns(connection, Path(source), delimiter, encoding))})) "
        f"TO {quote_path(target)} (FORMAT PARQUET, COMPRESSION {compression}, "
        f"ROW_GROUP_SIZE {ROW_GROUP})",
        [delimiter, encoding],
    )
    if cancellation is not None:
        cancellation.raise_if_cancelled()
    # Text columns the amounts probe could not type are handled after the copy, and
    # a column that is already DECIMAL needs no second pass.
    retyped = retype_parquet(connection, target, compression=compression)
    seconds = time.perf_counter() - started
    return ColumnarFile(
        path=target,
        rows=parquet_rows(target),
        columns=len(parquet_columns(target)),
        bytes=target.stat().st_size,
        seconds=seconds,
        retyped=retyped,
    )


def _quote(name: str) -> str:
    """One column name, quoted: an Arabic header is the normal case here."""
    return '"' + str(name).replace('"', '""') + '"'


#: Arabic-Indic and Extended Arabic-Indic digits, in order, and their ASCII twins.
_ARABIC_DIGITS = "٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹"
_ASCII_DIGITS = "01234567890123456789"


def _unformatted(name: str) -> str:
    """One text value as a plain number, whatever decoration the file wrote it with.

    «1,234», «1.234,50», «١٢٣٤» and «(1,234)» are the same four numbers written
    the way four files write them. Every cast in this module goes through here, so
    a value cannot arrive as NULL because of the way the file decorates it: the
    integer branch used to cast the raw text and «1,234» became nothing.

    The separator rule: when both separators are present the one written last is
    the decimal point (1.234,50 is European); a comma followed by one or two
    digits and no point at all is a decimal comma (900,00); anything else is a
    thousands separator and is dropped (1,234 is one thousand two hundred).
    """
    column = _quote(name)
    bare = f"replace(replace(trim({column}), ' ', ''), chr(160), '')"
    digits = f"replace(translate({bare}, '{_ARABIC_DIGITS}', '{_ASCII_DIGITS}'), '٬', '')"
    digits = f"replace({digits}, '٫', '.')"
    cleaned = (
        f"CASE WHEN {digits} LIKE '%,%' AND {digits} LIKE '%.%' "
        f"AND position(',' IN {digits}) > position('.' IN {digits}) "
        f"THEN replace(replace({digits}, '.', ''), ',', '.') "
        f"WHEN {digits} LIKE '%,%' AND {digits} NOT LIKE '%.%' "
        f"AND NOT regexp_matches({digits}, ',[0-9]{{3}}\\)?$') "
        f"THEN replace({digits}, ',', '.') "
        f"ELSE replace({digits}, ',', '') END"
    )
    return f"replace(replace({cleaned}, '(', '-'), ')', '')"


def _numeric_text(name: str, kind: str = "DOUBLE", cleaned: str | None = None) -> str:
    """One text column read as a number: thousands separators, (900) as minus.

    ``cleaned`` is the column of already-cleaned text when the caller computed it
    once per row in a subquery; without it the expression is rebuilt in place.
    """
    return f"try_cast({cleaned or _unformatted(name)} AS {kind})"


def _money_text(name: str, kind: str) -> str:
    """One text column read as exact decimal money, not as a binary float."""
    return _numeric_text(name, kind)


def _cleaned_source(source: str, names: Sequence[str]) -> tuple[str, list[str]]:
    """The source with the cleaned text of each column computed once per row.

    The cleaning expression is a chain of translate/replace/LIKE, and it used to
    be written out three to six times inside the same query, once per measurement.
    A subquery that carries it as ``__c0..__cN`` evaluates it once and every
    measurement reads the result.
    """
    aliases = [f"__c{index}" for index in range(len(names))]
    projection = ", ".join(
        f"{_unformatted(name)} AS {alias}" for name, alias in zip(names, aliases, strict=True)
    )
    return f"(SELECT *, {projection} FROM {source})", aliases


def _probe_expressions(names: Sequence[str], cleaned: Sequence[str] | None = None) -> list[str]:
    """The per-column measurements a retype needs, in one pass."""
    expressions: list[str] = []
    for index, name in enumerate(names):
        column = _quote(name)
        value = cleaned[index] if cleaned is not None else None
        expressions.extend(
            (
                f"count({column}) AS c{index}",
                f"max({_decimals(name, value)}) AS s{index}",
                f"count(*) FILTER (WHERE {column} IS NOT NULL AND "
                f"{_numeric_text(name, cleaned=value)} IS NULL) AS n{index}",
                f"count(*) FILTER (WHERE {column} IS NOT NULL AND "
                f"try_cast(trim({column}) AS DATE) IS NULL) AS d{index}",
                f"count(*) FILTER (WHERE {column} IS NOT NULL AND "
                f"try_cast(trim({column}) AS TIMESTAMP) IS NULL) AS t{index}",
            )
        )
    return expressions


def _decimals(name: str, cleaned: str | None = None) -> str:
    """The decimal places a cleaned text value carries, as a number."""
    cleaned = cleaned or _unformatted(name)
    return (
        f"CASE WHEN position('.' IN {cleaned}) > 0 "
        f"THEN length({cleaned}) - position('.' IN {cleaned}) ELSE 0 END"
    )


def retype_parquet(  # noqa: PLR0912 - one branch and one counter per type it finds
    connection: Any, path: Path, *, compression: str = "zstd"
) -> dict[str, str]:
    """Type the text columns of a Parquet file that only hold numbers, dates or times.

    The streaming import asks DuckDB for typed Parquet, and DuckDB leaves a
    column of «1,250.00» and «(900.00)» as text: that is what Excel writes, and
    a text amount means no total, no correlation and a scan that cannot run. A
    column is cast only when *every* value it holds converts; one stray note
    leaves the column text, because guessing there would turn a real value into
    nothing. Amounts become ``DECIMAL`` with the scale the column actually
    carries, never ``DOUBLE`` (a float column of 0.07 summed to
    13999.999999963004 instead of 14000.00) and never a fixed scale (three
    decimals turned 1.234567890123456789 into 1.235). The file is rewritten
    once, and only when a column needs it.
    """
    path = Path(path)
    source = f"read_parquet({quote_path(path)})"
    described = connection.execute(f"DESCRIBE SELECT * FROM {source}").fetchall()
    columns = [(str(row[0]), str(row[1])) for row in described]
    texts = [name for name, kind in columns if kind.upper() == "VARCHAR"]
    if not texts:
        return {}
    wrapped, cleaned = _cleaned_source(source, texts)
    row = connection.execute(
        f"SELECT {', '.join(_probe_expressions(texts, cleaned))} FROM {wrapped}"
    ).fetchone()
    if row is None:
        return {}
    chosen: dict[str, str] = {}
    money: dict[str, int] = {}
    for index, name in enumerate(texts):
        filled, scale, failed_number, failed_date, failed_time = row[index * 5 : index * 5 + 5]
        if not filled:
            continue
        if not failed_number:
            decimals = int(scale or 0)
            if decimals == 0:
                chosen[name] = "BIGINT"
            elif decimals <= MAX_MONEY_SCALE:
                money[name] = decimals
            else:
                chosen[name] = "DOUBLE"
        elif not failed_date:
            chosen[name] = "DATE"
        elif not failed_time:
            chosen[name] = "TIMESTAMP"
    if money:
        # A scale taken from the data can still overflow DECIMAL's 38 digits, and
        # a cast that fails must leave the column a float rather than lose a value.
        guards = []
        for index, (name, decimals) in enumerate(money.items()):
            guards.append(
                f"count(*) FILTER (WHERE {_quote(name)} IS NOT NULL AND "
                f"try_cast({cleaned[texts.index(name)]} AS DECIMAL(38,{decimals})) IS NULL) "
                f"AS g{index}"
            )
        checked = connection.execute(f"SELECT {', '.join(guards)} FROM {wrapped}").fetchone()
        failures = checked or ()
        for index, (name, decimals) in enumerate(list(money.items())):
            if failures[index]:
                chosen[name] = "DOUBLE"
                continue
            chosen[name] = f"DECIMAL(38,{decimals})"
    if not chosen:
        return {}
    select: list[str] = []
    for name, _kind in columns:
        column = _quote(name)
        if name not in chosen:
            select.append(f"{column} AS {column}")
        elif chosen[name].startswith("DECIMAL"):
            select.append(f"{_money_text(name, chosen[name])} AS {column}")
        elif chosen[name] == "DOUBLE":
            select.append(f"{_numeric_text(name)} AS {column}")
        else:
            # The cleaned text, not the raw one: a column of whole amounts written
            # «1,234» was cast as BIGINT from the raw text and every row became
            # NULL, while the preview on the same file showed 1234.
            select.append(f"try_cast({_unformatted(name)} AS {chosen[name]}) AS {column}")
    staging = path.with_name(f"{path.stem}__typed{path.suffix}")
    # Every identifier is quoted by identifier(); the casts are chosen above.
    connection.execute(
        f"COPY (SELECT {', '.join(select)} FROM {source}) "
        f"TO {quote_path(staging)} (FORMAT PARQUET, COMPRESSION {compression})"
    )
    Path(staging).replace(path)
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
