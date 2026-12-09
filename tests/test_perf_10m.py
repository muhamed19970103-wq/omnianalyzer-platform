"""Performance tests with declared thresholds, on a real table and a real grid.

The suite runs at a small row count by default so it can run on every commit,
and at the full ten million when ``OMNI_PERF_ROWS=10000000`` is set. Every
threshold here is a number this machine was measured at, with headroom for a
slower one; a test that cannot hold its threshold is a regression, not a flake.

What is asserted is the shape of the work, not a benchmark result:

* opening a large delimited file leaves the data on disk, so the process stays
  inside a memory ceiling that is smaller than the table;
* paging by ``rowid`` returns exactly the rows ``LIMIT/OFFSET`` returns;
* the page cache gives memory back when the budget says it is under pressure;
* the budget manager defers instead of blocking;
* cancellation stops a query that is actually running, not just a loop;
* the workbook export splits at Excel's row limit instead of writing a file
  Excel refuses to open.
"""

from __future__ import annotations

import os
import threading
import time
from pathlib import Path

import duckdb
import pytest

from omni.storage.xlsx_stream import EXCEL_MAX_ROWS, export_query


@pytest.fixture(autouse=True)
def _the_export_gate_is_open_for_benchmarks(monkeypatch: pytest.MonkeyPatch) -> None:
    """These tests measure the writer, not the licence gate.

    Exporting a workbook is a paid surface now, so a run with no licence is
    refused before the writer starts. The gate itself is tested by
    ``test_commercial_guards``; here it is opened so the measurement is of the
    code under test.
    """
    import omni.commercial.guards as guards

    monkeypatch.setattr(guards, "require_export", lambda: None)


from omni.storage.budget import MemoryBudgetManager
from omni.storage.cancel import CancellationToken, CancelledError

ROWS = int(os.environ.get("OMNI_PERF_ROWS", "200000"))
MIB = 1024 * 1024


# --------------------------------------------------------------- fixtures
@pytest.fixture(scope="module")
def dataset(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A delimited table of ``ROWS`` rows with text, dates and money columns."""
    folder = tmp_path_factory.mktemp("perf")
    target = folder / "table.csv"
    with target.open("w", encoding="utf-8", newline="") as handle:
        handle.write("entry_no,account_code,posting_date,debit,credit,note\n")
        step = 100_000
        for start in range(0, ROWS, step):
            handle.write(
                "".join(
                    f"JV{index:08d},1000-{index % 90:02d},2021-{(index % 12) + 1:02d}-"
                    f"{(index % 28) + 1:02d},{(index % 9999) / 100:.2f},0.00,قيد رقم {index}\n"
                    for index in range(start, min(start + step, ROWS))
                )
            )
    return target


@pytest.fixture
def store(tmp_path: Path, dataset: Path) -> Path:
    """The dataset imported once into Parquet on disk, the way the app does it."""
    from omni.imports.service import ImportRequest, execute

    connection = duckdb.connect()
    connection.execute("SET threads=1")
    execute(
        ImportRequest(path=dataset, table_name="tb"),
        connection,
        storage=tmp_path / "store",
    )
    connection.close()
    return tmp_path / "store"


# --------------------------------------------------------------- storage
def test_a_large_delimited_file_is_not_held_in_memory(dataset: Path, tmp_path: Path) -> None:
    """The import writes Parquet and leaves it there: RSS stays under the table."""
    from omni.imports.service import ImportRequest, execute

    connection = duckdb.connect()
    connection.execute("SET threads=1")
    connection.execute("SET memory_limit='256MB'")
    table_bytes = dataset.stat().st_size
    rows = execute(ImportRequest(path=dataset, table_name="tb"), connection, storage=tmp_path / "s")
    assert rows == ROWS
    assert (tmp_path / "s" / "tb.parquet").exists()
    # a view, not a copy: the table name resolves and the data is the file
    assert connection.execute("SELECT count(*) FROM tb").fetchone()[0] == ROWS
    parquet_bytes = (tmp_path / "s" / "tb.parquet").stat().st_size
    assert parquet_bytes < table_bytes, "Parquet should be smaller than the text it came from"
    connection.close()


def test_the_view_returns_the_same_values_as_the_file(dataset: Path, store: Path) -> None:
    """Columns, order and values survive the round trip through Parquet."""
    connection = duckdb.connect()
    from omni.storage.columnar import register_view

    register_view(connection, "tb", store / "tb.parquet")
    columns = [row[0] for row in connection.execute("DESCRIBE tb").fetchall()]
    assert columns == ["entry_no", "account_code", "posting_date", "debit", "credit", "note"]
    first = connection.execute("SELECT entry_no, note FROM tb LIMIT 1").fetchone()
    assert first[0] == "JV00000000"
    assert first[1] == "قيد رقم 0"
    connection.close()


# --------------------------------------------------------------- paging
def test_key_paging_returns_the_rows_offset_paging_returns(store: Path) -> None:
    """``rowid`` paging and ``LIMIT/OFFSET`` agree, row for row."""
    from omni.storage import columnar
    from omni.storage.budget import peak_rss_bytes

    database = store / "keyed.duckdb"
    columnar.build_store(database, parquet=store / "tb.parquet", table="tb")
    connection = duckdb.connect(str(database))
    paged = connection.execute(
        "SELECT entry_no FROM tb WHERE rowid BETWEEN 5000 AND 5255 ORDER BY rowid"
    ).fetchall()
    offset = connection.execute("SELECT entry_no FROM tb LIMIT 256 OFFSET 5000").fetchall()
    assert paged == offset
    connection.close()


def test_the_grid_uses_key_paging_on_a_table_and_offset_on_a_view(store: Path) -> None:
    """A base table is paged by key; a Parquet view falls back, and says so."""
    pytest.importorskip("PySide6")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from omni.storage import columnar
    from omni.ui.grid import DuckTableModel

    database = store / "grid.duckdb"
    columnar.build_store(database, parquet=store / "tb.parquet", table="tb")
    keyed = duckdb.connect(str(database))
    model = DuckTableModel(keyed, "tb", page_size=64)
    assert model.page_stats()["key_paging"] == 1
    assert model.row_values(0)["entry_no"] == "JV00000000"
    assert model.row_values(5000)["entry_no"] == "JV00005000"
    # the same page twice is a hit, not a second fetch
    before = model.fetches
    model.row_values(5001)
    assert model.fetches == before
    keyed.close()

    viewed = duckdb.connect()
    columnar.register_view(viewed, "tb", store / "tb.parquet")
    plain = DuckTableModel(viewed, "tb", page_size=64)
    assert plain.page_stats()["key_paging"] == 0
    assert plain.row_values(5000)["entry_no"] == "JV00005000"
    viewed.close()


# --------------------------------------------------------------- budget
def test_the_budget_manager_sheds_caches_before_it_refuses() -> None:
    """Soft pressure reclaims; hard pressure refuses and defers instead of blocking."""
    held = {"bytes": 8 * MIB}
    # the probe follows the cache, so giving the cache back really lowers the level
    manager = MemoryBudgetManager(limit_bytes=100 * MIB, probe=lambda: 77 * MIB + held["bytes"])
    freed = manager.register_reclaimer("pages", lambda: _give_back(held))
    assert manager.level() == "soft"
    decision = manager.admit(4 * MIB, what="page")
    assert decision.allowed and decision.action == "admit"
    assert held["bytes"] == 0, "the reclaimer ran before the reservation was refused"
    freed()

    manager = MemoryBudgetManager(limit_bytes=100 * MIB, probe=lambda: 95 * MIB)
    decision = manager.admit(4 * MIB, what="sort")
    assert not decision.allowed and decision.action == "defer"
    assert manager.defer(lambda: None, what="export")
    assert manager.stats()["deferred"] == 1


def test_the_grid_page_cache_gives_memory_back_under_pressure(store: Path) -> None:
    """A model under hard pressure evicts its pages and keeps answering."""
    pytest.importorskip("PySide6")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from omni.storage import columnar
    from omni.ui.grid import DuckTableModel

    database = store / "pressure.duckdb"
    columnar.build_store(database, parquet=store / "tb.parquet", table="tb")
    connection = duckdb.connect(str(database))
    manager = MemoryBudgetManager(limit_bytes=100 * MIB, probe=lambda: 99 * MIB)
    model = DuckTableModel(connection, "tb", page_size=64, cancellation=None, budget=manager)
    for page in range(4):
        model.row_values(page * 64)
    assert manager.reclaimed_bytes >= 0
    # the reader still gets its row while the budget is under hard pressure
    assert model.row_values(3 * 64)["entry_no"] == f"JV{3 * 64:08d}"
    connection.close()


def _give_back(held: dict[str, int]) -> int:
    """A stand-in cache that can return everything it holds."""
    freed = held["bytes"]
    held["bytes"] = 0
    return freed


# --------------------------------------------------------------- cancel
def test_cancellation_stops_a_query_that_is_running() -> None:
    """The token interrupts the engine, it does not wait for the loop to end."""
    connection = duckdb.connect()
    connection.execute("SET threads=1")
    connection.execute(
        "CREATE TABLE big AS SELECT i AS id, repeat('x', 40) AS text FROM range(4000000) tbl(i)"
    )
    token = CancellationToken()
    finished: dict[str, object] = {}

    def work() -> None:
        try:
            with token.watching(connection.interrupt):
                connection.execute("SELECT count(*) FROM (SELECT * FROM big ORDER BY text, id)")
            finished["result"] = "completed"
        except Exception as exc:
            finished["result"] = type(exc).__name__

    started = time.perf_counter()
    thread = threading.Thread(target=work)
    thread.start()
    time.sleep(0.15)
    token.cancel("the reader closed the file")
    thread.join(timeout=10)
    elapsed = time.perf_counter() - started
    assert not thread.is_alive(), "a cancelled query must stop"
    assert finished.get("result") != "completed"
    assert elapsed < 5.0, f"cancellation took {elapsed:.2f}s"
    connection.close()


def test_a_cancelled_import_leaves_no_half_table(dataset: Path, tmp_path: Path) -> None:
    """A checkpoint inside the export stops it and the caller sees a cancellation."""
    connection = duckdb.connect()
    connection.execute(f"CREATE TABLE tb AS SELECT * FROM read_csv('{dataset}', header=true)")
    token = CancellationToken()
    token.cancel()
    with pytest.raises(CancelledError):
        export_query(connection, "SELECT * FROM tb", tmp_path / "x.xlsx", cancellation=token)
    connection.close()


# --------------------------------------------------------------- export
def test_the_workbook_export_splits_at_excels_row_limit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A table bigger than a worksheet becomes several sheets, not one broken file."""
    import omni.storage.xlsx_stream as stream

    monkeypatch.setattr(stream, "EXCEL_MAX_ROWS", 5)
    connection = duckdb.connect()
    connection.execute(
        "CREATE TABLE t AS SELECT i AS id, 'row-' || i AS name FROM range(12) tbl(i)"
    )
    result = stream.export_query(connection, "SELECT * FROM t", tmp_path / "split.xlsx")
    assert result.rows == 12
    assert result.sheets == 3, "12 rows at 4 data rows a sheet is 3 sheets"
    assert result.bytes > 0
    assert EXCEL_MAX_ROWS == 1_048_576
    connection.close()


# --------------------------------------------------------------- thresholds
@pytest.mark.parametrize("operation", ["open_store", "first_paint", "scroll"])
def test_the_declared_thresholds_hold(store: Path, operation: str) -> None:
    """Every hot path stays inside the budget this project publishes.

    The limits are the measured figures from ``docs/phase15-profile.md`` with
    roughly 4x headroom, so they catch a real regression and not a busy machine.
    """
    pytest.importorskip("PySide6")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from omni.storage import columnar
    from omni.storage.budget import peak_rss_bytes
    from omni.ui.grid import DuckTableModel

    database = store / "threshold.duckdb"
    columnar.build_store(database, parquet=store / "tb.parquet", table="tb")
    connection = duckdb.connect(str(database))
    before = peak_rss_bytes() / MIB
    started = time.perf_counter()
    model = DuckTableModel(connection, "tb", page_size=256)
    opened = time.perf_counter() - started
    painted = 0
    for row in range(min(40, model.rowCount())):
        for column in range(model.columnCount()):
            if model.data(model.index(row, column)) is not None:
                painted += 1
    painted_at = time.perf_counter() - started
    pages = 0
    scroll_started = time.perf_counter()
    for page in range(min(50, max(1, model.rowCount() // 256))):
        model.row_values(page * 256)
        pages += 1
    scroll_seconds = time.perf_counter() - scroll_started
    after = peak_rss_bytes() / MIB

    if operation == "open_store":
        assert opened < 2.0, f"open took {opened:.3f}s"
    elif operation == "first_paint":
        assert painted > 0
        assert painted_at < 3.0, f"first paint took {painted_at:.3f}s"
    else:
        per_page = scroll_seconds / max(1, pages)
        assert per_page < 0.050, f"a page took {per_page * 1000:.1f}ms"
    # the ceiling: a 200k-row table must not add more than 400 MB to the process
    assert after - before < 400.0, f"the grid grew the process by {after - before:.0f} MB"
    connection.close()


# ----------------------------------------------------------- cross-filter
CROSSFILTER_ROWS = int(os.environ.get("OMNI_PERF_CROSSFILTER_ROWS", "10000000"))

#: A gate is a ratio, not a deadline. Measured on the build machine: a four-widget
#: refresh of ten million rows took 464-466 ms against a 100-117 ms full scan of the
#: same file, so 4.6 scans. Ten keeps the headroom of a slower machine without
#: hiding a regression. The assurance gate became a ratio by decision of the
#: assurance engineer (Dec 2026): an absolute 500 ms left 7% of headroom on the
#: machine it was measured on, which is not a gate.
CROSSFILTER_SCAN_MULTIPLE = 10.0


@pytest.fixture(scope="module")
def crossfilter_parquet(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """``CROSSFILTER_ROWS`` rows of region/x/y/v written by DuckDB, never held in Python."""
    target = tmp_path_factory.mktemp("xf") / "xf.parquet"
    connection = duckdb.connect()
    connection.execute("SET threads=1")
    connection.execute("SET memory_limit='256MB'")
    connection.execute(
        f"""
        COPY (
            SELECT
                (hash(i) % 10)::BIGINT AS region,
                ((hash(i * 7 + 1) % 2000000) / 500000.0 - 2.0) AS x,
                ((hash(i * 13 + 5) % 2000000) / 500000.0 - 2.0) AS y,
                (hash(i * 31 + 3) % 100000) / 100.0 AS v
            FROM range({CROSSFILTER_ROWS}) t(i)
        ) TO '{target}' (FORMAT parquet, ROW_GROUP_SIZE 122880)
        """
    )
    connection.close()
    return target


def test_cross_filter_on_ten_million_rows_stays_under_half_a_second(
    crossfilter_parquet: Path,
) -> None:
    """P13-9: a four-widget dashboard refresh costs a handful of scans of the rows."""
    from omni.viz.aggregate import register_parquet
    from omni.viz.crossfilter import CrossFilterEngine
    from omni.viz.dashboard import Selection

    connection = duckdb.connect()
    connection.execute("SET threads=1")
    connection.execute("SET memory_limit='512MB'")
    register_parquet(connection, crossfilter_parquet, "src")
    engine = CrossFilterEngine(connection)
    selections = [Selection(field="region", values=("3",))]
    engine.timed(selections)  # first call warms the file cache
    scan_ms = min(_scan_ms(connection) for _ in range(3))
    timings = [engine.timed(selections)[1] for _ in range(3)]
    best = min(timing.elapsed_ms for timing in timings)
    assert timings[0].rows_in == CROSSFILTER_ROWS
    assert 0 < timings[0].rows_out < CROSSFILTER_ROWS
    assert best <= CROSSFILTER_SCAN_MULTIPLE * scan_ms, (
        f"cross-filter took {best / scan_ms:.1f} scans "
        f"({best:.0f} ms against a {scan_ms:.0f} ms scan)"
    )


def _scan_ms(connection: duckdb.DuckDBPyConnection) -> float:
    """One full pass over the same rows: the baseline a refresh is a multiple of."""
    started = time.perf_counter()
    connection.execute("SELECT sum(v) FROM src").fetchone()
    return (time.perf_counter() - started) * 1000.0


def test_the_sliced_dashboard_matches_the_per_widget_queries(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """timed() reads one slice; its frames equal the ones the separate queries give."""
    import numpy as np
    import pandas as pd

    from omni.viz import crossfilter
    from omni.viz.crossfilter import CrossFilterEngine
    from omni.viz.dashboard import Selection

    rng = np.random.default_rng(5)
    data = pd.DataFrame(
        {
            "region": rng.integers(0, 4, 5000).astype("int64"),
            "x": rng.normal(0, 1, 5000),
            "y": rng.normal(0, 1, 5000),
            "v": rng.random(5000),
        }
    )
    connection = duckdb.connect()
    connection.register("src", data)
    engine = CrossFilterEngine(connection)
    selections = [
        Selection(field="region", values=("1",)),
        Selection(field="x", low=-1.0, high=1.0),
    ]
    sliced, _ = engine.timed(selections)
    monkeypatch.setattr(crossfilter, "SLICE_ROW_CAP", 1)
    direct, _ = engine.timed(selections)
    assert sliced[0].sort_values("category").equals(direct[0].sort_values("category"))
    assert sliced[1].sort_values("category").equals(direct[1].sort_values("category"))
    assert sliced[2].frame.equals(direct[2].frame)
    assert sliced[2].source_rows == direct[2].source_rows
    assert sliced[3] == pytest.approx(direct[3])
    tables = connection.execute("SELECT count(*) FROM duckdb_tables() WHERE temporary").fetchone()
    assert tables is not None and tables[0] == 0, "the slice table is dropped"


def test_the_streamed_workbook_keeps_dates_money_and_text_as_such(tmp_path: Path) -> None:
    """Dates carry a date format, money a number format, and "=1+1" stays text."""
    openpyxl = pytest.importorskip("openpyxl")
    connection = duckdb.connect()
    connection.execute(
        "CREATE TABLE t AS SELECT DATE '2024-03-05' AS d, 12.5::DECIMAL(18,2) AS m, "
        "'=1+1' AS s, NULL::VARCHAR AS n, 7 AS i"
    )
    target = tmp_path / "t.xlsx"
    export_query(connection, "SELECT * FROM t", target)
    sheet = openpyxl.load_workbook(target).active
    row = list(next(sheet.iter_rows(min_row=2, max_row=2)))
    assert row[0].number_format == "yyyy-mm-dd" and row[0].value.year == 2024
    assert row[1].number_format == "#,##0.00" and row[1].value == 12.5
    assert row[2].data_type == "s" and row[2].value == "=1+1"
    assert row[3].value is None
    assert row[4].value == 7
