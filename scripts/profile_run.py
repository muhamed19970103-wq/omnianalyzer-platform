#!/usr/bin/env python3
"""Measure the real paths on this machine and print the numbers with their command.

Every figure here comes from a call that actually ran, timed with
``time.perf_counter`` around the call itself. The machine facts are printed with
them, because a number without the machine it was measured on is not a result.

Nothing is extrapolated and nothing is estimated: a path that cannot run here is
listed as not measured with the reason, and the report says so.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import sys
import tempfile
import time
from collections.abc import Callable
from datetime import date, timedelta
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

REPEATS = 3


def _timed(call: Callable[[], Any]) -> tuple[float, Any]:
    """Run a call and return its best-of-REPEATS seconds and its last result."""
    best = float("inf")
    result: Any = None
    for _ in range(REPEATS):
        started = time.perf_counter()
        result = call()
        best = min(best, time.perf_counter() - started)
    return best, result


def _machine() -> dict[str, Any]:
    """What this was measured on."""
    return {
        "python": platform.python_version(),
        "platform": platform.platform(),
        "cpu_count": os.cpu_count(),
        "machine": platform.machine(),
    }


def _csv(path: Path, rows: int, columns: int = 8) -> Path:
    """Write a deterministic CSV of ``rows`` rows and ``columns`` columns."""
    header = ",".join(["id", "region", "amount"] + [f"c{index}" for index in range(columns - 3)])
    with path.open("w", encoding="utf-8") as handle:
        handle.write(header + "\n")
        for index in range(rows):
            values = [str(index), "القاهرة" if index % 2 else "الجيزة", f"{index % 1000}.25"]
            values += [str(index % (column + 7)) for column in range(columns - 3)]
            handle.write(",".join(values) + "\n")
    return path


def measure_ingest(rows: int, folder: Path) -> dict[str, Any]:
    """Load and profile one CSV of ``rows`` rows."""
    from omni.api import load_table, profile_table

    table_path = _csv(folder / f"ingest-{rows}.csv", rows)
    load_seconds, table = _timed(lambda: load_table(table_path))
    profile_seconds, profile = _timed(lambda: profile_table(table))
    return {
        "path": "api.load_table + api.profile_table",
        "rows": rows,
        "columns": table.row_count and len(table.columns),
        "load_seconds": round(load_seconds, 4),
        "profile_seconds": round(profile_seconds, 4),
        "rows_per_second": round(rows / (load_seconds + profile_seconds)),
        "profiled_columns": profile.columns,
        "file_bytes": table_path.stat().st_size,
    }


def measure_batch(files: int, folder: Path) -> dict[str, Any]:
    """Run a batch over ``files`` small CSVs."""
    from omni.batch import run_batch

    batch_folder = folder / "batch"
    batch_folder.mkdir()
    for index in range(files):
        _csv(batch_folder / f"f{index:05d}.csv", 20, columns=4)
    seconds, result = _timed(lambda: run_batch(batch_folder, workers=4))
    return {
        "path": "batch.run_batch",
        "files": files,
        "succeeded": result.succeeded,
        "failed": result.failed,
        "seconds": round(seconds, 3),
        "files_per_second": round(files / seconds, 1),
    }


def measure_chart(rows: int, folder: Path) -> dict[str, Any]:
    """Draw one chart from a CSV of ``rows`` rows."""
    from omni.api import load_table, render_chart

    table_path = _csv(folder / f"chart-{rows}.csv", rows)
    table = load_table(table_path)
    out = folder / "chart.png"
    seconds, _ = _timed(
        lambda: render_chart(
            table, x="region", y="amount", out=out, title_ar="رسم", title_en="Chart"
        )
    )
    return {
        "path": "api.render_chart (png)",
        "rows": rows,
        "seconds": round(seconds, 3),
        "bytes": out.stat().st_size,
    }


def measure_report(rows: int, folder: Path) -> dict[str, Any]:
    """Build a report from a committed dataset version of ``rows`` rows."""
    import pyarrow as pa

    from omni.reporting.project_report import build_from_version
    from omni.storage.project import Project

    root = folder / "project"
    # Closed in the finally at the end of the measurement: on Windows an open
    # connection keeps catalog.db locked, and the temporary folder could not be
    # removed (WinError 32 in run 48855195281).
    project = Project.create(root, "قياس")
    dataset_id = project.versions.create_dataset("قياس", dataset_id="measure")
    table = pa.table(
        {
            "region": ["القاهرة" if index % 2 else "الجيزة" for index in range(rows)],
            "amount": [index % 1000 for index in range(rows)],
        }
    )
    try:
        project.commit_table(dataset_id, table)
        seconds, built = _timed(
            lambda: build_from_version(root, dataset_id, out=folder / "report.json")
        )
        return {
            "path": "report.build_from_version",
            "rows": rows,
            "seconds": round(seconds, 3),
            "numbers": built["numbers"],
            "report_bytes": Path(built["report"]).stat().st_size,
        }
    finally:
        project.close()


def measure_licence(count: int = 50) -> dict[str, Any]:
    """Verify a signed licence ``count`` times."""
    from omni.licensing import (
        Edition,
        LicenceClaims,
        TrustedKeys,
        generate_keypair,
        mint,
        read_public_key,
        verify_document,
    )

    private_pem, public_pem = generate_keypair()
    trusted = TrustedKeys.of({"PROFILE": read_public_key(public_pem.decode())})
    today = date(2026, 12, 8)
    document = mint(
        LicenceClaims(
            licence_id="PROFILE-1",
            holder="قياس",
            edition=Edition.PROFESSIONAL,
            issued=today,
            expires=today + timedelta(days=30),
        ),
        private_pem,
        key_id="PROFILE",
    )
    seconds, check = _timed(
        lambda: [verify_document(document, trusted, now=today) for _ in range(count)]
    )
    return {
        "path": "licensing.verify_document (ed25519)",
        "count": count,
        "seconds": round(seconds, 4),
        "per_second": round(count / seconds, 1),
        "state": check[-1].state.value,
    }


def measure_audit(folder: Path, count: int = 500) -> dict[str, Any]:
    """Append ``count`` audit entries, then verify the chain."""
    from omni.audit import AuditLog

    log = AuditLog(folder / "audit.jsonl", key=b"profile-key")
    append_seconds, _ = _timed(
        lambda: [
            log.append(actor="قياس", action="dataset.read", target=f"row-{index}")
            for index in range(count)
        ]
    )
    verify_seconds, verdict = _timed(log.verify)
    return {
        "path": "audit.AuditLog append + verify",
        "entries": count,
        "append_seconds": round(append_seconds, 4),
        "append_per_second": round(count / append_seconds, 1),
        "verify_seconds": round(verify_seconds, 4),
        "verify_ok": verdict[0],
    }


def measure_pii(count: int = 200) -> dict[str, Any]:
    """Mask ``count`` short texts."""
    from omni.security import mask

    text = "اتصل على 01012345678 أو راسل ahmed.ali@example.com بخصوص 4111 1111 1111 1111"
    seconds, result = _timed(lambda: [mask(text) for _ in range(count)])
    return {
        "path": "security.mask",
        "count": count,
        "seconds": round(seconds, 4),
        "per_second": round(count / seconds, 1),
        "findings_per_text": len(result[-1].findings),
    }


def main(argv: list[str] | None = None) -> int:
    """Measure every path and print the report."""
    parser = argparse.ArgumentParser(description="Measure the real paths")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--rows", type=int, default=100_000)
    parser.add_argument("--files", type=int, default=1000)
    args = parser.parse_args(argv)
    report: dict[str, Any] = {"machine": _machine(), "repeats": REPEATS, "measured": []}
    with tempfile.TemporaryDirectory() as raw:
        folder = Path(raw)
        report["measured"].append(measure_ingest(args.rows, folder))
        report["measured"].append(measure_batch(args.files, folder))
        report["measured"].append(measure_chart(args.rows, folder))
        report["measured"].append(measure_report(20_000, folder))
        report["measured"].append(measure_licence())
        report["measured"].append(measure_audit(folder))
        report["measured"].append(measure_pii())
    report["not_measured"] = [
        "REST service latency: needs a running server; measured separately in the benchmark report",
        "Windows build and installer: needs Windows",
    ]
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        machine = report["machine"]
        print(
            f"machine: python {machine['python']} | {machine['platform']} | cpus={machine['cpu_count']}"
        )
        for item in report["measured"]:
            print(json.dumps(item, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
