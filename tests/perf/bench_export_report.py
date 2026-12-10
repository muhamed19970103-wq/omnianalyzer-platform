"""Measure the export path on a large file: real numbers, one run, one machine.

A script, not a gate: it prints and writes /tmp/measure-results.json, and the
numbers it produced on 10 December 2026 are quoted in INTEGRATION.md. Run it
with the reporting package on the path:

    PYTHONPATH=src python tests/perf/bench_export_report.py
"""

# ruff: noqa: T201, S108 - a benchmark prints its numbers and writes to a
# directory it creates under the system temp folder.

from __future__ import annotations

import json
import os
import platform
import shutil
import time
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
import pyarrow as pa

from omni.reporting import background, pdf, xlsx
from omni.reporting.project_report import build_from_version
from omni.reporting.table_report import build_from_table, write_report
from omni.reporting.templates import PROFESSIONS
from omni.storage.project import Project

OUT = Path("/tmp/measure-out")
shutil.rmtree(OUT, ignore_errors=True)
OUT.mkdir(parents=True)
ROWS = 1_000_000
TABLE_ROWS = 1_000_000


def timed(label: str, work):
    start = time.perf_counter()
    value = work()
    took = time.perf_counter() - start
    print(f"{label}: {took:.3f}s", flush=True)
    return took, value


results: dict[str, object] = {}

rng = np.random.default_rng(20251210)
frame = pd.DataFrame(
    {
        "region": rng.choice(["القاهرة", "الجيزة", "أسوان", "الإسكندرية"], ROWS),
        "qty": rng.integers(1, 500, ROWS),
        "unit_price": rng.random(ROWS).round(2),
        "customer": rng.integers(1, 5000, ROWS),
        "month": rng.integers(1, 13, ROWS),
        "vat": rng.random(ROWS).round(2),
        "cost": rng.random(ROWS).round(2),
        "note": rng.choice(["أ", "ب", "ج"], ROWS),
    }
)

# --- 1. a report from a committed version of a 1,000,000-row dataset ---------
root = OUT / "proj"
project = Project.create(root, "قياس")
dataset = project.versions.create_dataset("sales", dataset_id="sales")
took_commit, _version = timed(
    f"commit {ROWS:,} rows",
    lambda: project.commit_table(dataset, pa.Table.from_pandas(frame, preserve_index=False)),
)
project.close()
results["rows"] = ROWS
results["commit_seconds"] = round(took_commit, 3)

took_build, built_version = timed(
    "build_from_version (a report from that version)",
    lambda: build_from_version(root, "sales", out=OUT / "big.json"),
)
results["build_from_version_seconds"] = round(took_build, 3)
results["report_json_bytes"] = Path(built_version["report"]).stat().st_size
results["evidence_arrow_bytes"] = Path(built_version["source"]).stat().st_size

# --- 2. the screen's path: a report from an open table ----------------------
connection = duckdb.connect()
connection.execute("SET threads TO 1")
connection.register("src", frame.iloc[:TABLE_ROWS])
took_build_table, table_report = timed(
    f"build_from_table ({TABLE_ROWS:,} rows, writes the evidence workbook first)",
    lambda: build_from_table(connection, "src", template=PROFESSIONS[0], out=OUT / "screen.docx"),
)
results["table_rows"] = TABLE_ROWS
results["build_from_table_seconds"] = round(took_build_table, 3)
results["evidence_xlsx_bytes"] = table_report.source.stat().st_size
results["evidence_rows_written"] = table_report.rows

for name, work in (
    ("write docx", lambda: write_report(table_report.report, OUT / "screen.docx")),
    ("write html", lambda: write_report(table_report.report, OUT / "screen.html")),
    ("render xlsx", lambda: xlsx.to_xlsx(table_report.report, OUT / "screen.xlsx")),
    ("render pdf", lambda: pdf.to_pdf(table_report.report, OUT / "screen.pdf")),
):
    took, path = timed(name, work)
    key = name.replace(" ", "_")
    results[f"{key}_seconds"] = round(took, 3)
    results[f"{key}_bytes"] = Path(path).stat().st_size

took_all, _ = timed(
    "whole screen export (build + docx write), second run",
    lambda: write_report(
        build_from_table(
            connection, "src", template=PROFESSIONS[0], out=OUT / "screen2.docx"
        ).report,
        OUT / "screen2.docx",
    ),
)
results["screen_export_total_seconds"] = round(took_all, 3)

# --- 3. the same export through the background job --------------------------
started = time.perf_counter()
job = background.export_in_background(
    (
        "building",
        lambda: build_from_table(connection, "src", template=PROFESSIONS[0], out=OUT / "bg.docx"),
    ),
    ("writing", lambda: write_report(job.result.report, OUT / "bg.docx")),
)
launch = time.perf_counter() - started
written = job.wait(600)
results["background_launch_returned_in_seconds"] = round(launch, 4)
results["background_total_seconds"] = round(time.perf_counter() - started, 3)
results["background_bytes"] = written.stat().st_size

results["machine"] = {
    "python": platform.python_version(),
    "system": f"{platform.system()} {platform.machine()}",
    "cpu_count": os.cpu_count(),
}
print(json.dumps(results, ensure_ascii=False, indent=2))
Path("/tmp/measure-results.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
