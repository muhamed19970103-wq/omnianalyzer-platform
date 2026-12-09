"""Out-of-core benchmark: generate a large dataset and scan it under a budget.

Kept in the package (not only in ``scripts/``) so the CLI can run it and so the
report's numbers can be reproduced with one command::

    omni bench spill --rows 100000000 --budget-mb 1
"""

from __future__ import annotations

import resource
import tempfile
import time
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.compute as pc
from pyarrow import ipc

from omni.storage.budget import MemoryBudget

MIB = 1024 * 1024
SCHEMA = pa.schema([("id", pa.int64()), ("region", pa.int32()), ("total", pa.int64())])


def generate(rows: int, target: Path, batch_rows: int = 100_000) -> dict[str, float]:
    """Stream ``rows`` rows into an Arrow IPC stream file, batch by batch."""
    target.parent.mkdir(parents=True, exist_ok=True)
    started = time.perf_counter()
    written = 0
    with ipc.new_stream(str(target), SCHEMA) as writer:
        for start in range(0, rows, batch_rows):
            stop = min(start + batch_rows, rows)
            size = stop - start
            batch = pa.record_batch(
                [
                    pa.array(range(start, stop), type=pa.int64()),
                    pa.array([i % 5 for i in range(size)], type=pa.int32()),
                    pa.array([(i % 1000) * 3 for i in range(size)], type=pa.int64()),
                ],
                schema=SCHEMA,
            )
            writer.write_batch(batch)
            written += size
    elapsed = time.perf_counter() - started
    return {"rows": float(written), "seconds": elapsed, "bytes": float(target.stat().st_size)}


def scan(source: Path, budget_mb: int, spill_dir: Path) -> dict[str, float]:
    """Read the file back under a hard memory budget, spilling what does not fit."""
    budget = MemoryBudget(limit_bytes=budget_mb * MIB, spill_dir=spill_dir)
    started = time.perf_counter()
    rows = 0
    total = 0
    spills = 0
    # A plain file handle, not a memory map: mmap pages count toward RSS and make
    # a 2 GB input look like a 2 GB process even when the budget is 1 MB.
    with source.open("rb") as handle:
        for batch in ipc.open_stream(handle):
            table = pa.Table.from_batches([batch])
            nbytes = table.nbytes
            if not budget.try_reserve(nbytes, what="batch"):
                spill = budget.spill(table, tag="bench")
                spills += 1
                table = spill.read()
                spill.delete()
            else:
                budget.release(nbytes)
            rows += table.num_rows
            total += int(pc.sum(table.column("total")).as_py() or 0)
    elapsed = time.perf_counter() - started
    return {
        "rows": float(rows),
        "seconds": elapsed,
        "sum_total": float(total),
        "spills": float(spills),
        "budget_refusals": float(budget.refusals),
    }


def run(
    rows: int,
    *,
    budget_mb: int = 64,
    batch_rows: int = 100_000,
    workdir: Path | None = None,
) -> dict[str, Any]:
    """Generate, scan and return the measured report."""
    workdir = Path(workdir) if workdir is not None else Path(tempfile.gettempdir()) / "omni-bench"
    workdir.mkdir(parents=True, exist_ok=True)
    source = workdir / f"rows-{rows}.arrow"
    generation = generate(rows, source, batch_rows)
    scanning = scan(source, budget_mb, workdir / "spill")
    # POSIX only: the Windows type checker has no such names, and on the
    # platforms that do have them the ignore is unused, which the second code
    # in the list silences.
    maxrss_mb = (
        resource.getrusage(  # type: ignore[attr-defined, unused-ignore]
            resource.RUSAGE_SELF  # type: ignore[attr-defined, unused-ignore]
        ).ru_maxrss
        / 1024
    )
    return {
        "rows": rows,
        "budget_mb": budget_mb,
        "batch_rows": batch_rows,
        "file_bytes": int(generation["bytes"]),
        "generate_seconds": round(generation["seconds"], 3),
        "generate_rows_per_second": int(rows / generation["seconds"]),
        "scan_seconds": round(scanning["seconds"], 3),
        "scan_rows_per_second": int(rows / scanning["seconds"]),
        "spills": int(scanning["spills"]),
        "budget_refusals": int(scanning["budget_refusals"]),
        "sum_total": int(scanning["sum_total"]),
        "maxrss_mb": round(maxrss_mb, 1),
        "source_file": str(source),
    }
