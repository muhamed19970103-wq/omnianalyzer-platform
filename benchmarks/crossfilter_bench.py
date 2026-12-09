"""Cross-filter timing on 10M rows (P13-9): cold and warm, with peak RSS."""

from __future__ import annotations

import json
import resource
import sys
import time
from pathlib import Path

import duckdb

from omni.viz.aggregate import register_parquet
from omni.viz.crossfilter import CrossFilterEngine
from omni.viz.dashboard import Selection


def main(path: str) -> None:
    connection = duckdb.connect()
    connection.execute("SET threads=1")
    connection.execute("SET memory_limit='512MB'")
    register_parquet(connection, Path(path), "src")
    engine = CrossFilterEngine(connection)
    one = [Selection(field="region", values=("3",))]
    two = [*one, Selection(field="x", low=-1.0, high=1.0)]
    out = {}
    for name, selections in (("one_selection", one), ("two_selections", two)):
        runs = []
        for _ in range(5):
            started = time.perf_counter()
            _, timing = engine.timed(selections)
            runs.append(round(timing.elapsed_ms, 1))
        out[name] = {"runs_ms": runs, "rows_out": timing.rows_out, "rows_in": timing.rows_in}
    out["peak_rss_mb"] = round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1)
    print(json.dumps(out))


if __name__ == "__main__":
    main(sys.argv[1])
