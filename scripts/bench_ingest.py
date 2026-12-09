"""10-million-row ingestion benchmark with bounded memory.

Generates a delimited text file once, then streams it into Arrow under a hard
memory budget and reports the real time, the peak resident memory and the spills.

    .venv/bin/python scripts/bench_ingest.py --rows 10000000 --budget-mb 64
"""

from __future__ import annotations

import argparse
import json
import resource
import tempfile
import time
from pathlib import Path

from omni.ingest.streaming import stream_text_to_arrow
from omni.storage.budget import MemoryBudget

MIB = 1024 * 1024


def generate_csv(path: Path, rows: int) -> float:
    """Write ``rows`` rows of a realistic table, streaming to disk."""
    started = time.perf_counter()
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        handle.write("id,region,qty,price,total\n")
        for start in range(0, rows, 100_000):
            stop = min(start + 100_000, rows)
            block = [
                f"{index},r{index % 7},{index % 13},{(index % 1000) / 100:.2f},{(index % 997) * 1.5:.2f}\n"
                for index in range(start, stop)
            ]
            handle.write("".join(block))
    return time.perf_counter() - started


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--rows", type=int, default=1_000_000)
    parser.add_argument("--budget-mb", type=int, default=64)
    parser.add_argument("--batch-rows", type=int, default=50_000)
    parser.add_argument("--workdir", default=str(Path(tempfile.gettempdir()) / "omni-ingest-bench"))
    parser.add_argument("--reuse", action="store_true", help="reuse an existing CSV")
    args = parser.parse_args()

    workdir = Path(args.workdir)
    source = workdir / f"rows-{args.rows}.csv"
    if args.reuse and source.exists():
        generation_seconds = 0.0
    else:
        generation_seconds = generate_csv(source, args.rows)
    target = workdir / f"rows-{args.rows}.arrow"
    budget = MemoryBudget(limit_bytes=args.budget_mb * MIB, spill_dir=workdir / "spill")
    started = time.perf_counter()
    result = stream_text_to_arrow(source, target, budget=budget, batch_rows=args.batch_rows)
    wall = time.perf_counter() - started
    report = {
        "rows": result.rows,
        "columns": result.columns,
        "csv_bytes": source.stat().st_size,
        "csv_generation_seconds": round(generation_seconds, 3),
        "ingest_seconds": round(result.seconds, 3),
        "wall_seconds": round(wall, 3),
        "rows_per_second": int(result.rows / result.seconds) if result.seconds else 0,
        "arrow_bytes": result.output_bytes,
        "spills": result.spills,
        "budget_refusals": result.budget_refusals,
        "peak_accounted_mb": round(result.peak_accounted_bytes / MIB, 1),
        "maxrss_mb": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1),
        "encoding": result.encoding,
        "delimiter": result.delimiter,
        "kinds": [profile.kind.value for profile in result.profiles],
    }
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
