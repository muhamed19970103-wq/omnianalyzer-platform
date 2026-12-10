"""Measure aggregation and sorting over millions of points, on this machine.

This file is a script, so it prints; ``T201`` is waived for it on purpose.

Run it directly (``python -m tests.perf.bench_aggregate_millions``) to get the
numbers a report can quote:

* rows, wall clock and peak memory for a group-by, a full sort, a two-dimensional
  binning and an in-memory Polars group-by and sort;
* the machine the numbers came from, because a development container is not the
  Windows workstation the client runs.

Nothing here is a gate. A gate with an absolute millisecond budget passes and
fails with no line changed; the gate lives in
``tests/test_analysis_scale_millions.py`` and compares against a reference pass
measured in the same run.
"""

# ruff: noqa: T201, S608 - a benchmark prints its numbers, writes to a temp
# directory it creates, and builds SQL from its own constants.

from __future__ import annotations

import json
import os
import platform
import resource
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

import duckdb
import polars as pl

from omni.viz.aggregate import bin2d

ROWS = int(os.environ.get("OMNI_BENCH_ROWS", "5000000"))
WORK = Path(os.environ.get("OMNI_BENCH_DIR", tempfile.gettempdir())) / "omni-bench"


def peak_mb() -> float:
    """Peak resident memory of this process, in MiB, as the kernel records it."""
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0


def machine() -> dict[str, Any]:
    """What the numbers below belong to, so nobody reads them as a Windows figure."""
    total_mb = 0.0
    meminfo = Path("/proc/meminfo")
    if meminfo.is_file():
        for line in meminfo.read_text(encoding="utf-8").splitlines():
            if line.startswith("MemTotal:"):
                total_mb = round(int(line.split()[1]) / 1024.0, 1)
    return {
        "platform": platform.platform(),
        "cpu_count": os.cpu_count(),
        "cpu_model": _cpu_model(),
        "ram_mb": total_mb,
        "python": platform.python_version(),
        "duckdb": duckdb.__version__,
        "polars": _polars_version(),
        "note": "development container (Linux), not the client's Windows workstation",
    }


def _cpu_model() -> str:
    cpuinfo = Path("/proc/cpuinfo")
    if not cpuinfo.is_file():
        return ""
    for line in cpuinfo.read_text(encoding="utf-8").splitlines():
        if line.startswith("model name"):
            return line.split(":", 1)[1].strip()
    return ""


def _polars_version() -> str:
    return pl.__version__


def build_parquet(target: Path, rows: int) -> Path:
    """A points table of ``rows`` rows: two measures, one category, one timestamp."""
    target.parent.mkdir(parents=True, exist_ok=True)
    connection = duckdb.connect()
    connection.execute("SET threads=1")
    connection.execute(
        f"""
        COPY (
            SELECT
                (i % 1000)::INTEGER AS category,
                (i % 7919) / 7919.0 AS x,
                ((i * 37) % 10007) / 10007.0 AS y,
                (i % 5000)::INTEGER AS amount,
                TIMESTAMP '2021-01-01' + to_seconds(i % 31536000) AS ts
            FROM range({rows}) AS t(i)
        ) TO '{target}' (FORMAT PARQUET, COMPRESSION SNAPPY)
        """
    )
    connection.close()
    return target


def measure(label: str, call: Any, rows: int, results: list[dict[str, Any]]) -> None:
    started = time.perf_counter()
    call()
    elapsed_ms = (time.perf_counter() - started) * 1000
    results.append(
        {
            "step": label,
            "rows": rows,
            "elapsed_ms": round(elapsed_ms, 1),
            "rows_per_second": round(rows / (elapsed_ms / 1000), 1) if elapsed_ms else None,
            "peak_rss_mb_after": round(peak_mb(), 1),
        }
    )
    print(f"{label:38s} {elapsed_ms:9.1f} ms  peak {peak_mb():7.1f} MiB", flush=True)


def main() -> int:
    rows = ROWS
    parquet = build_parquet(WORK / f"points-{rows}.parquet", rows)
    results: list[dict[str, Any]] = []
    connection = duckdb.connect()
    connection.execute("SET threads=1")
    connection.execute("SET memory_limit='2GB'")
    connection.execute(f"CREATE OR REPLACE VIEW src AS SELECT * FROM read_parquet('{parquet}')")

    measure(
        "reference scan (count + sum)",
        lambda: connection.execute("SELECT count(*), sum(amount) FROM src").fetchall(),
        rows,
        results,
    )
    measure(
        "group by category (count, avg)",
        lambda: connection.execute(
            "SELECT category, count(*), avg(y) FROM src GROUP BY 1 ORDER BY 1"
        ).fetchall(),
        rows,
        results,
    )
    measure(
        "full sort by y (arrow)",
        lambda: connection.execute("SELECT y FROM src ORDER BY y").to_arrow_table(),
        rows,
        results,
    )
    measure(
        "sort by category, y (arrow)",
        lambda: connection.execute("SELECT category, y FROM src ORDER BY 1, 2").to_arrow_table(),
        rows,
        results,
    )
    measure(
        "fetch 5M rows into python objects",
        lambda: connection.execute("SELECT category, y FROM src").fetchall(),
        rows,
        results,
    )
    measure(
        "top 10 by y",
        lambda: connection.execute("SELECT y FROM src ORDER BY y DESC LIMIT 10").fetchall(),
        rows,
        results,
    )

    for grid in ("rect", "hex"):
        result = bin2d(connection, "x", "y", bins=(160, 120), grid=grid, source="src")
        results.append(
            {
                "step": f"bin2d {grid} 160x120",
                "rows": rows,
                "elapsed_ms": round(result.elapsed_ms, 1),
                "cells": int(result.plotted_rows),
                "peak_rss_mb_after": round(peak_mb(), 1),
            }
        )
        print(
            f"bin2d {grid:31s} {result.elapsed_ms:9.1f} ms  peak {peak_mb():7.1f} MiB", flush=True
        )
    connection.close()

    frame = pl.read_parquet(parquet)
    measure(
        "polars group by category",
        lambda: frame.group_by("category").agg(pl.len(), pl.col("y").mean()),
        rows,
        results,
    )
    measure("polars sort by y", lambda: frame.sort("y"), rows, results)

    report = {"rows": rows, "machine": machine(), "steps": results, "parquet": str(parquet)}
    out = WORK / f"bench-{rows}.json"
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report["machine"], ensure_ascii=False, indent=2))
    print(f"written to {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
