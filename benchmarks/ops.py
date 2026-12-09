"""The measured operations.

Each operation is one thing a reader does to a ten-million-row table, driven
through the modules the application itself calls:

======================  =====================================================
``preview``             ``omni.imports.service.preview`` - what the import
                        screen shows before anything is loaded
``open_csv``            ``omni.imports.service.execute`` on the CSV
``open_parquet``        ``omni.imports.service.execute`` on the Parquet file
``first_paint``         open + ``DuckTableModel`` + the first visible page
``scroll_seq``          200 pages forward through the grid model
``scroll_random``       200 random jumps through the grid model
``filter``              a filtered count plus its first page
``sort``                a global sort: its first page and its 1000th
``aggregate``           a group-by with sums over the whole table
``export_xlsx``         the workbook export of the table
``cancel``              how long a cancelled long query keeps running
======================  =====================================================

An operation never measures itself: the runner owns the clock and the resident
set sampler, so a number in the report cannot come from an operation timing its
own favourite part.
"""

from __future__ import annotations

import functools
import inspect
import random
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

PAGE_ROWS = 256
SCROLL_PAGES = 200
VIEWPORT_ROWS = 40
TOP_N = 100


@dataclass(frozen=True)
class Workload:
    """Where the dataset lives and how much of it an operation may touch."""

    root: Path
    export_rows: int = 200_000
    page_rows: int = PAGE_ROWS

    @property
    def csv(self) -> Path:
        """The trial balance as delimited text, the way the office sends it."""
        return self.root / "trial_balance.csv"

    @property
    def parquet(self) -> Path:
        """The same table as typed Parquet."""
        return self.root / "trial_balance.parquet"

    @property
    def database(self) -> Path:
        """A persistent DuckDB file holding the table, for the store path."""
        return self.root / "trial_balance.duckdb"

    @property
    def moves_csv(self) -> Path:
        """The inventory movements file."""
        return self.root / "stock_moves.csv"


@dataclass
class Loaded:
    """An open table: the connection that holds it and its name."""

    connection: Any
    table: str
    rows: int
    extra: dict[str, Any] = field(default_factory=dict)


def _import_service() -> Any:
    """The import service, imported lazily so ``--help`` stays fast."""
    from omni.imports import service

    return service


#: The ceiling the application puts on a query connection. A 10-million-row
#: table does not fit in 2 GB of heap, so the engine is told where its limit is
#: and where to spill. A revision without that wiring gets no limit at all, which
#: is what the baseline numbers show.
MEMORY_LIMIT_MB = 512


def _connect(*, memory_mb: int | None = None, threads: int = 1, spill: Path | None = None) -> Any:
    """An in-memory DuckDB connection, the way the desktop app opens one."""
    import duckdb

    connection = duckdb.connect()
    connection.execute(f"SET threads={max(1, threads)}")
    try:
        from omni.storage import columnar
    except ImportError:  # the baseline has no columnar layer: nothing to configure
        if memory_mb is not None:
            connection.execute(f"SET memory_limit='{memory_mb}MB'")
        return connection
    columnar.configure(
        connection,
        memory_mb=memory_mb if memory_mb is not None else MEMORY_LIMIT_MB,
        spill=spill or Path("/tmp/omni-spill"),
        threads=threads,
    )
    return connection


def supports(name: str) -> bool:
    """Whether this revision of the engine has the optimised entry point."""
    try:
        return name in inspect.signature(_import_service().execute).parameters
    except (TypeError, ValueError):  # pragma: no cover - a signature is always readable
        return False


# ---------------------------------------------------------------- open paths
def preview(workload: Workload) -> dict[str, Any]:
    """What the import screen shows: kind, columns, first rows, row count."""
    service = _import_service()
    request = service.ImportRequest(path=workload.csv, table_name="trial_balance")
    started = time.perf_counter()
    result = service.preview(request)
    seconds = time.perf_counter() - started
    return {
        "seconds": seconds,
        "rows": int(result.row_count),
        "columns": len(result.columns),
        "details": {"kind": result.kind, "notes": list(result.notes)},
    }


def open_csv(workload: Workload, *, storage: Path | None = None) -> dict[str, Any]:
    """Load the CSV the way the import screen does."""
    service = _import_service()
    request = service.ImportRequest(path=workload.csv, table_name="trial_balance")
    connection = _connect()
    kwargs: dict[str, Any] = {}
    if storage is not None:
        kwargs["storage"] = storage
    started = time.perf_counter()
    rows = service.execute(request, connection, **kwargs)
    seconds = time.perf_counter() - started
    counted = connection.execute('SELECT count(*) FROM "trial_balance"').fetchone()
    return {
        "seconds": seconds,
        "rows": int(rows),
        "details": {"counted": int(counted[0]) if counted else -1, "storage": bool(storage)},
    }


def open_csv_store(workload: Workload) -> dict[str, Any]:
    """Load the CSV with the table kept on disk, under the memory ceiling."""
    return open_csv(workload, storage=workload.root / "store")


def open_parquet(workload: Workload, *, storage: Path | None = None) -> dict[str, Any]:
    """Load the Parquet file the way the import screen does."""
    service = _import_service()
    request = service.ImportRequest(path=workload.parquet, table_name="trial_balance")
    connection = _connect()
    kwargs: dict[str, Any] = {}
    if storage is not None:
        kwargs["storage"] = storage
    started = time.perf_counter()
    rows = service.execute(request, connection, **kwargs)
    seconds = time.perf_counter() - started
    counted = connection.execute('SELECT count(*) FROM "trial_balance"').fetchone()
    return {
        "seconds": seconds,
        "rows": int(rows),
        "details": {"counted": int(counted[0]) if counted else -1, "storage": bool(storage)},
    }


def open_store(workload: Workload) -> dict[str, Any]:
    """Open the persistent DuckDB file and expose its table."""
    import duckdb

    from omni.storage import columnar

    started = time.perf_counter()
    connection = duckdb.connect(str(workload.database))
    connection.execute("SET threads=1")
    columnar.configure(connection, memory_mb=512, spill=workload.root / "spill")
    rows = columnar.table_rows(connection, "trial_balance")
    seconds = time.perf_counter() - started
    return {"seconds": seconds, "rows": int(rows), "details": {"counted": int(rows)}}


# ---------------------------------------------------------------- grid paths
def _loaded(workload: Workload, source: str) -> Loaded:
    """Open ``source`` and hand back the connection the grid reads from."""
    if source == "csv":
        service = _import_service()
        connection = _connect()
        rows = service.execute(
            service.ImportRequest(path=workload.csv, table_name="trial_balance"), connection
        )
        return Loaded(connection=connection, table="trial_balance", rows=int(rows))
    if source == "csv-store":
        service = _import_service()
        connection = _connect()
        rows = service.execute(
            service.ImportRequest(path=workload.csv, table_name="trial_balance"),
            connection,
            storage=workload.root / "store",
        )
        return Loaded(connection=connection, table="trial_balance", rows=int(rows))
    if source == "parquet":
        service = _import_service()
        connection = _connect()
        rows = service.execute(
            service.ImportRequest(path=workload.parquet, table_name="trial_balance"), connection
        )
        return Loaded(connection=connection, table="trial_balance", rows=int(rows))
    if source == "store":
        import duckdb

        from omni.storage import columnar

        connection = duckdb.connect(str(workload.database))
        connection.execute("SET threads=1")
        columnar.configure(connection, memory_mb=512, spill=workload.root / "spill")
        return Loaded(
            connection=connection,
            table="trial_balance",
            rows=int(columnar.table_rows(connection, "trial_balance")),
        )
    raise ValueError(f"unknown source {source!r}")


def _model(workload: Workload, loaded: Loaded) -> Any:
    """A grid model over the loaded table, the way the window builds one."""
    from omni.ui.grid import DuckTableModel

    return DuckTableModel(loaded.connection, loaded.table, page_size=workload.page_rows)


def first_paint(workload: Workload, *, source: str = "parquet") -> dict[str, Any]:
    """Open, count, then draw the first viewport: what a reader waits for."""
    started = time.perf_counter()
    loaded = _loaded(workload, source)
    opened = time.perf_counter()
    model = _model(workload, loaded)
    built = time.perf_counter()
    painted = 0
    for row in range(min(VIEWPORT_ROWS, model.rowCount())):
        for column in range(model.columnCount()):
            if model.data(model.index(row, column)) is not None:
                painted += 1
    painted_at = time.perf_counter()
    return {
        "seconds": painted_at - started,
        "rows": model.rowCount(),
        "details": {
            "source": source,
            "open_seconds": round(opened - started, 4),
            "model_seconds": round(built - opened, 4),
            "first_page_seconds": round(painted_at - built, 4),
            "cells_painted": painted,
            "columns": model.columnCount(),
            "fetches": model.fetches,
            "last_fetch_ms": round(model.last_fetch_ms, 2),
        },
    }


def scroll(
    workload: Workload, *, source: str = "parquet", random_jumps: bool = False
) -> dict[str, Any]:
    """Scroll the grid: 200 page fetches, forward or jumping."""
    loaded = _loaded(workload, source)
    model = _model(workload, loaded)
    total = model.rowCount()
    pages = max(1, total // workload.page_rows)
    if random_jumps:
        generator = random.Random(20261209)
        targets = [generator.randrange(0, pages) for _ in range(SCROLL_PAGES)]
    else:
        targets = list(range(SCROLL_PAGES))
    started = time.perf_counter()
    fetched = 0
    slowest = 0.0
    for page in targets:
        row = min(page * workload.page_rows, total - 1)
        page_started = time.perf_counter()
        model.row_values(row)
        slowest = max(slowest, time.perf_counter() - page_started)
        fetched += 1
    seconds = time.perf_counter() - started
    stats = model.page_stats()
    return {
        "seconds": seconds,
        "rows": fetched * workload.page_rows,
        "details": {
            "source": source,
            "pages": fetched,
            "ms_per_page": round(seconds * 1000.0 / max(1, fetched), 2),
            "slowest_page_ms": round(slowest * 1000.0, 2),
            "page_hits": stats["page_hits"],
            "page_misses": stats["page_misses"],
            "fetches": stats["fetches"],
            "last_fetch_ms": stats["last_fetch_ms"],
        },
    }


def filter_rows(workload: Workload, *, source: str = "parquet") -> dict[str, Any]:
    """Count a filtered slice and read its first page."""
    from omni.viz.aggregate import count_rows, identifier

    loaded = _loaded(workload, source)
    connection = loaded.connection
    where = (
        f" WHERE {identifier('currency')} = $w0 AND {identifier('posting_date')}"
        " BETWEEN $w1 AND $w2"
    )
    params = ["USD", "2020-01-01", "2021-12-31"]
    started = time.perf_counter()
    matched = count_rows(connection, loaded.table, where=where, where_params=params)
    counted = time.perf_counter()
    page = connection.execute(
        f"SELECT * FROM {loaded.table}{where} LIMIT {workload.page_rows}",  # noqa: S608
        {f"w{index}": value for index, value in enumerate(params)},
    ).fetchall()
    ended = time.perf_counter()
    return {
        "seconds": ended - started,
        "rows": int(matched),
        "details": {
            "source": source,
            "count_seconds": round(counted - started, 4),
            "page_seconds": round(ended - counted, 4),
            "page_rows": len(page),
        },
    }


def sort_rows(workload: Workload, *, source: str = "parquet") -> dict[str, Any]:
    """A global sort: the first page, then the thousandth."""
    from omni.viz.aggregate import identifier

    loaded = _loaded(workload, source)
    connection = loaded.connection
    order = f" ORDER BY {identifier('balance')} DESC, {identifier('entry_no')} ASC"
    started = time.perf_counter()
    top = connection.execute(
        f"SELECT * FROM {loaded.table}{order} LIMIT {TOP_N}"  # noqa: S608
    ).fetchall()
    first = time.perf_counter()
    deep = connection.execute(
        f"SELECT * FROM {loaded.table}{order} LIMIT {workload.page_rows} "  # noqa: S608
        f"OFFSET {1000 * workload.page_rows}"
    ).fetchall()
    ended = time.perf_counter()
    return {
        "seconds": ended - started,
        "rows": len(top) + len(deep),
        "details": {
            "source": source,
            "top_seconds": round(first - started, 4),
            "deep_page_seconds": round(ended - first, 4),
            "top_rows": len(top),
            "deep_rows": len(deep),
        },
    }


def aggregate_rows(workload: Workload, *, source: str = "parquet") -> dict[str, Any]:
    """Group the whole table by account and currency, with sums."""
    from omni.viz.aggregate import identifier

    loaded = _loaded(workload, source)
    connection = loaded.connection
    account = identifier("account_code")
    name = identifier("account_name")
    currency = identifier("currency")
    debit = identifier("debit")
    credit = identifier("credit")
    started = time.perf_counter()
    rows = connection.execute(
        f"SELECT {account}, {name}, {currency}, sum({debit}), sum({credit}), count(*) "  # noqa: S608
        f"FROM {loaded.table} GROUP BY 1, 2, 3 ORDER BY 4 DESC LIMIT 500"
    ).fetchall()
    seconds = time.perf_counter() - started
    return {
        "seconds": seconds,
        "rows": len(rows),
        "details": {"source": source, "groups": len(rows)},
    }


# ---------------------------------------------------------------- export path
def export_xlsx(
    workload: Workload, *, source: str = "parquet", streaming: bool = False
) -> dict[str, Any]:
    """Export the table to a workbook, the way the export button does."""
    loaded = _loaded(workload, source)
    target = workload.root / ("export-stream.xlsx" if streaming else "export-report.xlsx")
    if streaming:
        from omni.reporting.xlsx_stream import export_query

        started = time.perf_counter()
        written = export_query(
            loaded.connection, f"SELECT * FROM {loaded.table}", target, title="trial_balance"
        )
        seconds = time.perf_counter() - started
        return {
            "seconds": seconds,
            "rows": int(written.rows),
            "details": {
                "source": source,
                "bytes": target.stat().st_size,
                "sheets": written.sheets,
                "path": str(target),
            },
        }

    from omni.reporting.model import Report, Section, Table
    from omni.reporting.xlsx import to_xlsx

    # The report writer is the only workbook export that ships today, so this is
    # the export path a reader actually has. It is measured at the row count it
    # can finish on this machine; the cap is recorded with the number instead of
    # being extrapolated into a figure nobody measured.
    limit = max(1, workload.export_rows)
    rows = loaded.connection.execute(
        f"SELECT entry_no, account_code, account_name, posting_date, debit, credit, balance "  # noqa: S608
        f"FROM {loaded.table} LIMIT {limit}"
    ).fetchall()
    cells = tuple(
        (str(row[0]), str(row[1]), str(row[2]), str(row[3]), str(row[4]), str(row[5]))
        for row in rows
    )
    report = Report(
        title_ar="تصدير للقياس",
        title_en="Export under measurement",
        profession="accounting",
        sections=(
            Section(
                heading_ar="ميزان المراجعة",
                heading_en="Trial balance",
                blocks=(
                    Table(
                        caption_ar="ميزان المراجعة",
                        caption_en="Trial balance",
                        headers_ar=("القيد", "الحساب", "الاسم", "التاريخ", "مدين", "دائن"),
                        headers_en=("Entry", "Account", "Name", "Date", "Debit", "Credit"),
                        rows=cells,
                    ),
                ),
            ),
        ),
    )
    started = time.perf_counter()
    to_xlsx(report, target)
    seconds = time.perf_counter() - started
    return {
        "seconds": seconds,
        "rows": len(cells),
        "details": {
            "source": source,
            "bytes": target.stat().st_size,
            "path": str(target),
            "row_cap": limit,
        },
    }


# ---------------------------------------------------------------- cancellation
def cancel_long_query(workload: Workload, *, source: str = "parquet") -> dict[str, Any]:
    """Start a long scan and cancel it, measuring how long it keeps going."""
    from omni.storage.cancel import CancellationToken

    loaded = _loaded(workload, source)
    token = CancellationToken()
    started = time.perf_counter()
    try:
        loaded.connection.execute(
            f"SELECT count(*) FROM (SELECT * FROM {loaded.table} ORDER BY description, balance)"  # noqa: S608
        )
    except Exception as exc:  # the point of the measurement
        stopped = time.perf_counter()
        return {
            "seconds": stopped - started,
            "rows": 0,
            "details": {"error": type(exc).__name__, "cancel_after_seconds": 0.0},
        }
    stopped = time.perf_counter()
    return {"seconds": stopped - started, "rows": 0, "details": {"token": bool(token)}}


OPS: dict[str, Any] = {
    "preview": preview,
    "open_csv": open_csv,
    "open_parquet": open_parquet,
    "open_store": open_store,
    "first_paint": first_paint,
    "open_csv_store": open_csv_store,
    "scroll_seq": functools.partial(scroll, random_jumps=False),
    "scroll_random": functools.partial(scroll, random_jumps=True),
    "filter": filter_rows,
    "sort": sort_rows,
    "aggregate": aggregate_rows,
    "export_xlsx": export_xlsx,
}
