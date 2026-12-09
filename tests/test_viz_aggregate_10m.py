"""Ten million points through the aggregation path, measured against the machine.

The gates here are ratios, not seconds: the same work on a slower machine must
still pass, and a machine that is faster must not hide a regression. Each test
measures its own baseline in this process first - one full scan of the same
file, the cost of copying the same arrays - and then holds the capability to a
multiple of it.

Measured on the build machine (one core, 2 GB): one full scan of the ten
million rows takes 0.10 s, binning them into a 160 x 120 grid takes 0.49 s
(4.8 scans), reducing the ten-million-point series takes 0.05 s (1.7 copies of
the arrays), and the process peaks at 242 MiB against a 203 MiB file.
"""

from __future__ import annotations

# The fixture writes its parquet with a COPY statement whose only interpolation is a
# tmp_path this file created, never caller input.
# ruff: noqa: S608
import time
from pathlib import Path

import duckdb
import numpy as np
import pytest

from omni.storage.budget import peak_rss_bytes
from omni.viz import entry

ROWS = 10_000_000
MIB = 1024 * 1024

#: Measured 4.8 full scans. Twice that, so a slower machine passes and a real
#: regression (a second pass over the rows, a lost push-down) does not.
SCAN_MULTIPLE = 10.0

#: Measured 1.7 copies of the arrays.
COPY_MULTIPLE = 6.0

#: Measured no growth at all: DuckDB streams. A whole extra copy of the file in
#: memory would be 1.0, so 1.5 leaves room and still catches a materialisation.
FILE_MULTIPLE = 1.5


def _peak_mib() -> float:
    """Peak resident set size of this process, in MiB, on any platform.

    ``resource`` is POSIX only: a Windows run could not even import this file, so
    the ten-million-row measurement existed only on Linux. The reader behind this
    call asks the platform it is on.
    """
    return peak_rss_bytes() / MIB


@pytest.fixture(scope="module")
def points(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Ten million rows written by DuckDB itself, so Python never holds them."""
    target = tmp_path_factory.mktemp("ten-million") / "points.parquet"
    connection = duckdb.connect()
    connection.execute("SET threads=1")
    connection.execute("SET memory_limit='1GB'")
    connection.execute(
        f"""
        COPY (
            SELECT
                (hash(i) % 10)::BIGINT AS region,
                ((hash(i * 7 + 1) % 2000000) / 500000.0 - 2.0) AS x,
                ((hash(i * 13 + 5) % 2000000) / 500000.0 - 2.0) AS y,
                (hash(i * 31 + 3) % 100000) / 100.0 AS v
            FROM range({ROWS}) t(i)
        ) TO '{target}' (FORMAT parquet, ROW_GROUP_SIZE 122880)
        """
    )
    connection.close()
    return target


@pytest.fixture
def connection(points: Path) -> duckdb.DuckDBPyConnection:
    """A connection with the ten million rows registered as the layer's source."""
    handle = duckdb.connect()
    handle.execute("SET threads=1")
    handle.execute("SET memory_limit='1GB'")
    entry.register()["viz.aggregate.register_parquet"](handle, points, "src")
    yield handle
    handle.close()


def _full_scan_seconds(connection: duckdb.DuckDBPyConnection) -> float:
    """The cheapest query that still reads every row: a sum over one column."""
    best = float("inf")
    for _ in range(3):
        started = time.perf_counter()
        entry.register()["viz.aggregate.scalar"](connection, "SELECT sum(v) FROM src")
        best = min(best, time.perf_counter() - started)
    return best


def test_ten_million_points_bin_into_a_grid_within_ten_full_scans(
    connection: duckdb.DuckDBPyConnection,
) -> None:
    """Binning costs a few scans of the same rows, not a second pipeline."""
    scan = _full_scan_seconds(connection)
    bin2d = entry.register()["viz.aggregate.bin2d"]
    started = time.perf_counter()
    result = bin2d(connection, "x", "y", bins=(160, 120))
    elapsed = time.perf_counter() - started
    assert result.source_rows == ROWS
    assert result.plotted_rows == 160 * 120, "every cell of the grid is drawn"
    assert result.method == "bin"
    assert elapsed <= SCAN_MULTIPLE * scan, (
        f"binning took {elapsed / scan:.1f} full scans ({elapsed:.2f}s against a {scan:.3f}s scan)"
    )

    # the reader is told what happened to the data, and with what
    reduction = result.downsampling(160 * 120)
    assert reduction.source_points == ROWS
    assert reduction.target_points == 160 * 120


def test_ten_million_points_do_not_grow_the_process_past_the_file(
    connection: duckdb.DuckDBPyConnection, points: Path
) -> None:
    """Peak memory stays near the file on disk: the rows are streamed, not held."""
    bin2d = entry.register()["viz.aggregate.bin2d"]
    bin2d(connection, "x", "y", bins=(80, 60))  # warm the reader and its caches
    before = _peak_mib()
    bin2d(connection, "x", "y", bins=(160, 120))
    growth = _peak_mib() - before
    file_mib = points.stat().st_size / MIB
    assert growth < FILE_MULTIPLE * file_mib, (
        f"binning grew the process by {growth:.0f} MiB against a {file_mib:.0f} MiB file"
    )


def test_a_ten_million_point_series_reduces_cheaper_than_copying_it() -> None:
    """The line-chart path costs a few copies of the arrays and keeps the shape."""
    x = np.linspace(0.0, 1_000_000.0, ROWS)
    y = np.sin(x / 1000.0) * 100.0
    best_copy = float("inf")
    for _ in range(3):
        started = time.perf_counter()
        x.copy()
        y.copy()
        best_copy = min(best_copy, time.perf_counter() - started)
    downsample = entry.register()["viz.aggregate.downsample_series"]
    started = time.perf_counter()
    kept_x, kept_y, reduction = downsample(x, y, 2000)
    elapsed = time.perf_counter() - started
    assert len(kept_x) == len(kept_y) == 2000
    assert reduction.source_points == ROWS
    assert reduction.method == "lttb"
    assert elapsed <= COPY_MULTIPLE * best_copy, (
        f"downsampling took {elapsed / best_copy:.1f} copies ({elapsed:.3f}s)"
    )
