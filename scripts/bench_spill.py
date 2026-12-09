"""Measure the batched path that spills its partial state to disk.

The in-memory path in ``bench_rows.py`` holds the whole table, so its row ceiling
is the machine's RAM. This path reads one Parquet part at a time, aggregates that
part, and writes the small partial result to a spill directory, so live memory is
one batch plus the partials on disk rather than the whole table. The ceiling here
is free disk, not RAM, and the number reported is the largest row count that
actually completed on this machine.
"""

from __future__ import annotations

import argparse
import resource
import shutil
import time
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

BATCH = 500_000
COLUMNS = ["currency", "amount", "tax", "issued_on"]


def peak_mb() -> float:
    """Peak resident set size of this process, in megabytes."""
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024


def build(path: Path, rows: int) -> tuple[int, int]:
    """Append synthetic parts until the directory holds ``rows`` rows.

    Existing parts are kept, so a large table can be grown across several runs
    without rebuilding it.
    """
    path.mkdir(parents=True, exist_ok=True)
    existing = sorted(path.glob("part-*.parquet"))
    written = len(existing) * BATCH
    part = len(existing)
    while written < rows:
        size = min(BATCH, rows - written)
        frame = {
            "invoice_no": [f"INV-{written + i:09d}" for i in range(size)],
            "customer": [f"عميل رقم {written + i}" for i in range(size)],
            "currency": ["EGP" if (written + i) % 3 else "USD" for i in range(size)],
            "amount": [((written + i) % 100000) / 100 for i in range(size)],
            "tax": [((written + i) % 100000) / 100 * 0.14 for i in range(size)],
            "issued_on": [
                f"2026-{1 + (written + i) % 12:02d}-{1 + (written + i) % 28:02d}"
                for i in range(size)
            ],
        }
        pq.write_table(pa.table(frame), path / f"part-{part:05d}.parquet", compression="zstd")
        written += size
        part += 1
    total = sum(p.stat().st_size for p in path.glob("part-*.parquet"))
    return len(list(path.glob("part-*.parquet"))), total


def normalise(table: pa.Table) -> pa.Table:
    """Cast wide string columns to plain strings so partials merge.

    The first 100 parts were written by Polars (``large_string``) and the rest by
    PyArrow (``string``); Arrow refuses to concatenate two string widths, so the
    merge unifies them instead of failing.
    """
    fields = [
        pa.field(
            field.name,
            pa.string()
            if pa.types.is_string(field.type) or pa.types.is_large_string(field.type)
            else field.type,
        )
        for field in table.schema
    ]
    return table.cast(pa.schema(fields))


def spill_measure(path: Path, rows: int, spill: Path) -> dict[str, object]:
    """Aggregate the table in batches, spilling each partial result to disk."""
    if spill.exists():
        shutil.rmtree(spill)
    spill.mkdir(parents=True)
    parts = sorted(path.glob("part-*.parquet"))
    started = time.perf_counter()
    processed = 0
    partials = 0
    spill_bytes = 0
    for index, part in enumerate(parts):
        if processed >= rows:
            break
        table = pq.read_table(part, columns=COLUMNS)
        partial = table.group_by("currency").aggregate(
            [("amount", "sum"), ("amount", "count"), ("tax", "sum")]
        )
        target = spill / f"partial-{index:05d}.parquet"
        pq.write_table(partial, target, compression="zstd")
        spill_bytes += target.stat().st_size
        partials += 1
        processed += table.num_rows
        del table, partial
    elapsed = time.perf_counter() - started

    merge_started = time.perf_counter()
    merged = pa.concat_tables(
        [normalise(pq.read_table(p)) for p in sorted(spill.glob("partial-*.parquet"))]
    )
    totals = merged.group_by("currency").aggregate(
        [("amount_sum", "sum"), ("amount_count", "sum"), ("tax_sum", "sum")]
    )
    merge_seconds = time.perf_counter() - merge_started
    return {
        "rows": processed,
        "parts_read": partials,
        "batch_rows": BATCH,
        "spill_files": partials,
        "spill_bytes": spill_bytes,
        "scan_seconds": round(elapsed, 3),
        "merge_seconds": round(merge_seconds, 3),
        "peak_rss_mb": round(peak_mb(), 1),
        "totals": sorted(totals.to_pylist(), key=lambda row: row["currency"]),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--build-rows", type=int, default=0)
    parser.add_argument("--measure-rows", type=int, default=0)
    parser.add_argument("--path", default="/tmp/rows-bench")
    parser.add_argument("--spill", default="/tmp/spill-bench")
    args = parser.parse_args()
    path = Path(args.path)
    if args.build_rows:
        started = time.perf_counter()
        parts, total = build(path, args.build_rows)
        print(
            f"built to {args.build_rows} rows in {time.perf_counter() - started:.1f}s: "
            f"{parts} parts, {total} bytes, peak RSS {peak_mb():.1f} MB"
        )
    if args.measure_rows:
        result = spill_measure(path, args.measure_rows, Path(args.spill))
        print(result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
