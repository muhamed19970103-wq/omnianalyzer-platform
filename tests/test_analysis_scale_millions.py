"""Millions of points: the measured cost, gated against the same work done by hand.

``tests/perf/measurements.json`` is the reference a report quotes, with the row count
beside each number, so a report quotes a measurement instead of an estimate. That file
is tracked and a run must not rewrite it: a test that writes it leaves a change in the
tree nobody made by hand. A run records its own numbers in a temporary file, and the
tracked one stays the approved reference. Each gate compares against a
reference measured in the same run on the same machine, and the reference is the
cheapest honest form of the same work: a column read for the sort, a hand-written
binning group-by for the binning. An absolute millisecond budget is not used, because
it passes and fails with no line changed.

The machine is a development container. The report says so; these are not Windows
workstation figures.
"""

# ruff: noqa: S608 - the SQL here is built from constants in this file, not from input.

from __future__ import annotations

import os
import time
from itertools import pairwise
from pathlib import Path
from typing import Any

import duckdb
import pytest
from tests.perf_support import PERF_FACTOR, SORT_CEILING_MS, SORT_FACTOR, record_measurement

from omni.viz.aggregate import bin2d

ROWS = int(os.environ.get("OMNI_SCALE_ROWS", "2000000"))
MACHINE = "development container (Linux), not Windows"


@pytest.fixture(autouse=True)
def _measurements_go_to_a_temporary_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Record this run's numbers in a temporary file, never in the tracked reference."""
    monkeypatch.setattr("tests.perf_support.MEASUREMENTS", tmp_path / "measurements.json")


@pytest.fixture(scope="module")
def points(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A parquet points table of ``ROWS`` rows: two measures, a category, an amount."""
    target = tmp_path_factory.mktemp("scale") / f"points-{ROWS}.parquet"
    connection = duckdb.connect()
    connection.execute("SET threads=1")
    connection.execute(
        f"""
        COPY (
            SELECT
                (i % 1000)::INTEGER AS category,
                (i % 7919) / 7919.0 AS x,
                ((i * 37) % 10007) / 10007.0 AS y,
                (i % 5000)::INTEGER AS amount
            FROM range({ROWS}) AS t(i)
        ) TO '{target}' (FORMAT PARQUET)
        """
    )
    connection.close()
    return target


@pytest.fixture(scope="module")
def connection(points: Path) -> Any:
    live = duckdb.connect()
    live.execute("SET threads=1")
    live.execute("SET memory_limit='1500MB'")
    live.execute(f"CREATE OR REPLACE VIEW src AS SELECT * FROM read_parquet('{points}')")
    yield live
    live.close()


def _best_ms(call: Any, runs: int = 3) -> float:
    timings = []
    for _ in range(runs):
        started = time.perf_counter()
        call()
        timings.append((time.perf_counter() - started) * 1000)
    return min(timings)


def test_the_dataset_really_holds_the_rows_it_claims(connection: Any) -> None:
    """A benchmark over a table that silently lost rows measures nothing."""
    counted = connection.execute("SELECT count(*) FROM src").fetchone()[0]
    assert counted == ROWS


def test_a_group_by_over_millions_of_points_costs_a_few_scans(connection: Any) -> None:
    reference = _best_ms(
        lambda: connection.execute("SELECT count(*), sum(amount) FROM src").fetchall()
    )
    grouped = _best_ms(
        lambda: connection.execute(
            "SELECT category, count(*), avg(y) FROM src GROUP BY 1 ORDER BY 1"
        ).fetchall()
    )
    rows = connection.execute("SELECT category, count(*) FROM src GROUP BY 1").fetchall()
    assert sum(count for _, count in rows) == ROWS
    assert len(rows) == 1000
    record_measurement(
        "group_by_two_million_points",
        grouped,
        rows=ROWS,
        reference_ms=round(reference, 1),
        budget_ms=round(PERF_FACTOR * reference, 1),
        machine=MACHINE,
    )
    assert grouped < PERF_FACTOR * reference, (
        f"group by took {grouped:.0f} ms, {grouped / reference:.1f} times one scan "
        f"({reference:.0f} ms)"
    )


def test_a_full_sort_over_millions_of_points_is_ordered_and_bounded(connection: Any) -> None:
    reference = _best_ms(lambda: connection.execute("SELECT y FROM src").to_arrow_table())
    started = time.perf_counter()
    table = connection.execute("SELECT y FROM src ORDER BY y").to_arrow_table()
    sorted_ms = (time.perf_counter() - started) * 1000
    values = table.column("y").to_pylist()
    assert len(values) == ROWS
    assert all(left <= right for left, right in pairwise(values[:50_000]))
    record_measurement(
        "full_sort_two_million_points",
        sorted_ms,
        rows=ROWS,
        reference_ms=round(reference, 1),
        budget_ms=round(min(SORT_FACTOR * reference, SORT_CEILING_MS), 1),
        ceiling_ms=SORT_CEILING_MS,
        machine=MACHINE,
    )
    assert sorted_ms < SORT_FACTOR * reference, (
        f"sort took {sorted_ms:.0f} ms, {sorted_ms / reference:.1f} times one column read "
        f"({reference:.0f} ms)"
    )
    assert sorted_ms < SORT_CEILING_MS, (
        f"sort took {sorted_ms:.0f} ms, past the absolute ceiling of "
        f"{SORT_CEILING_MS:.0f} ms for {ROWS} rows"
    )


def test_binning_millions_of_points_keeps_every_row_and_stays_bounded(connection: Any) -> None:
    reference = _best_ms(
        lambda: connection.execute(
            "SELECT floor(x * 160)::INT AS bx, floor(y * 120)::INT AS by, count(*) "
            "FROM src GROUP BY 1, 2"
        ).fetchall()
    )
    results = [bin2d(connection, "x", "y", bins=(160, 120), source="src") for _ in range(3)]
    best = min(result.elapsed_ms for result in results)
    assert results[0].source_rows == ROWS
    assert 0 < results[0].plotted_rows <= 160 * 120
    counted = int(results[0].frame["n"].sum())
    assert counted == ROWS, f"the bins hold {counted} of {ROWS} rows"
    record_measurement(
        "bin2d_two_million_points",
        best,
        rows=ROWS,
        cells=int(results[0].plotted_rows),
        reference_ms=round(reference, 1),
        budget_ms=round(PERF_FACTOR * reference, 1),
        machine=MACHINE,
    )
    assert best < PERF_FACTOR * reference, (
        f"bin2d took {best:.0f} ms, {best / reference:.1f} times the hand-written binning "
        f"({reference:.0f} ms)"
    )
