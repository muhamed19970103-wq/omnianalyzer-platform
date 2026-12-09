"""Measure how many rows this machine can actually process, and at what memory.

Two modes so the peak RSS belongs to the analysis, not to the file build:
``--build-rows N`` writes the synthetic table, ``--measure-rows N`` reads it back
and runs a streaming group-by, a window over the whole frame, and a join.
"""

from __future__ import annotations

import argparse
import resource
import time
from pathlib import Path

import polars as pl

BATCH = 500_000


def peak_mb() -> float:
    """Peak resident set size of this process, in megabytes."""
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024


def build(path: Path, rows: int) -> None:
    """Write a synthetic invoice table as Parquet parts, one part per batch."""
    path.mkdir(parents=True, exist_ok=True)
    for stale in path.glob("part-*.parquet"):
        stale.unlink()
    written = 0
    part = 0
    while written < rows:
        size = min(BATCH, rows - written)
        frame = pl.DataFrame(
            {
                "invoice_no": [f"INV-{written + i:09d}" for i in range(size)],
                "customer": [f"عميل رقم {written + i}" for i in range(size)],
                "currency": ["EGP" if (written + i) % 3 else "USD" for i in range(size)],
                "amount": [((written + i) % 100000) / 100 for i in range(size)],
                "tax": [((written + i) % 100000) / 100 * 0.14 for i in range(size)],
                "issued_on": [
                    f"2026-{1 + (written + i) % 12:02d}-{1 + (written + i) % 28:02d}"
                    for i in range(size)
                ],
                "iban": [f"EG3800190005000000002{written + i:06d}" for i in range(size)],
                "note": ["فاتورة تجريبية للقياس"] * size,
            }
        )
        frame.write_parquet(path / f"part-{part:05d}.parquet", compression="zstd")
        written += size
        part += 1


def measure(path: Path, rows: int) -> dict[str, object]:
    """Stream a group-by, a window and a join over the file, and time each."""
    lazy = pl.scan_parquet(path / "part-*.parquet")
    timings: dict[str, float] = {}

    started = time.perf_counter()
    grouped = (
        lazy.group_by("currency")
        .agg(pl.len().alias("n"), pl.col("amount").sum().alias("total"))
        .collect(streaming=True)
    )
    timings["group_by_seconds"] = round(time.perf_counter() - started, 3)

    started = time.perf_counter()
    windowed = (
        lazy.with_columns(
            (pl.col("amount") / pl.col("amount").sum().over("currency")).alias("share"),
            pl.col("amount").cum_sum().over("currency").alias("running"),
        )
        .select(pl.col("share").sum().alias("share_sum"), pl.len().alias("rows"))
        .collect(streaming=True)
    )
    timings["window_seconds"] = round(time.perf_counter() - started, 3)

    started = time.perf_counter()
    joined = (
        lazy.join(grouped.lazy(), on="currency", how="left")
        .select(pl.len().alias("rows"), pl.col("total").max().alias("max_total"))
        .collect(streaming=True)
    )
    timings["join_seconds"] = round(time.perf_counter() - started, 3)

    return {
        "rows": rows,
        "file_bytes": sum(part.stat().st_size for part in path.glob("part-*.parquet")),
        "parts": len(list(path.glob("part-*.parquet"))),
        "group_by": grouped.to_dicts(),
        "window": windowed.to_dicts(),
        "join": joined.to_dicts(),
        "timings": timings,
        "peak_rss_mb": round(peak_mb(), 1),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--build-rows", type=int, default=0)
    parser.add_argument("--measure-rows", type=int, default=0)
    parser.add_argument("--path", default="/tmp/rows-bench")
    args = parser.parse_args()
    path = Path(args.path)
    if args.build_rows:
        started = time.perf_counter()
        build(path, args.build_rows)
        print(
            f"built {args.build_rows} rows in {time.perf_counter() - started:.1f}s, "
            f"{sum(part.stat().st_size for part in path.glob('part-*.parquet'))} bytes in "
            f"{len(list(path.glob('part-*.parquet')))} parts, peak RSS {peak_mb():.1f} MB"
        )
    if args.measure_rows:
        print(measure(path, args.measure_rows))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
