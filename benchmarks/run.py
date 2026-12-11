"""Run the performance operations and record real numbers.

Every operation runs in its own process, so the peak resident memory belongs to
that operation and nothing else, and so a 10-million-row path that runs out of
memory is recorded as an out-of-memory result instead of taking the suite down
with it. The parent process owns the clock, the resident-set sampler and the
ceiling; the child only runs the operation and prints what it did.

    python -m benchmarks.run --dataset /tmp/omni-perf --op all
    python -m benchmarks.run --dataset /tmp/omni-perf --op scroll_random --source store
    python -m benchmarks.run --op list

The result is one JSON document per run under ``benchmarks/results/``, with the
machine facts beside the numbers: a timing without the machine it was measured
on is not a result.
"""

from __future__ import annotations

import argparse
import inspect
import json
import os
import platform
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from benchmarks.ops import OPS, Workload

#: Bytes in a megabyte: the unit every memory and disk figure here is in.
MIB = 1024 * 1024

#: The ceiling the sampler enforces. This machine has 2 GB; a run that needs
#: more than this is a run that would die on the laptop the app ships to.
DEFAULT_RSS_LIMIT_MB = 1600

#: Operations that are cheap enough to repeat; the heavy ones run once.
REPEATS: dict[str, int] = {
    "preview": 3,
    "first_paint": 3,
    "scroll_seq": 3,
    "scroll_random": 3,
    "filter": 3,
    "sort": 3,
    "aggregate": 3,
    "open_parquet": 2,
    "open_csv_store": 1,
    "open_store": 3,
}

ORDER: tuple[str, ...] = (
    "preview",
    "open_csv",
    "open_csv_store",
    "open_parquet",
    "build_store",
    "open_store",
    "first_paint",
    "scroll_seq",
    "scroll_random",
    "filter",
    "sort",
    "aggregate",
    "export_xlsx",
)

RESULTS = Path(__file__).resolve().parent / "results"


def machine() -> dict[str, Any]:
    """What these numbers were measured on."""
    return {
        "python": platform.python_version(),
        "platform": platform.platform(),
        "machine": platform.machine(),
        "cpu_count": os.cpu_count(),
        "memory_mb": round(_total_memory_mb(), 1),
        "disk_total_mb": round(_disk_mb()[0], 1),
        "disk_free_mb": round(_disk_mb()[1], 1),
        "time": time.strftime("%Y-%m-%dT%H:%M:%S"),
    }


def _disk_mb(path: Path = RESULTS) -> tuple[float, float]:
    """Total and free space, in megabytes, on the disk the results land on.

    A timing is not a result without the machine, and a run that spills to disk
    is not the same run on a full disk as on an empty one. The path is the one
    this script writes to, so the number describes the disk the numbers came off.
    """
    try:
        usage = shutil.disk_usage(path)
    except OSError:  # pragma: no cover - a path that vanished
        return 0.0, 0.0
    return usage.total / MIB, usage.free / MIB


def _total_memory_mb() -> float:
    """Total physical memory, from ``/proc`` when it is there."""
    try:
        with open("/proc/meminfo", encoding="utf-8") as handle:
            for line in handle:
                if line.startswith("MemTotal:"):
                    return float(line.split()[1]) / 1024.0
    except OSError:  # pragma: no cover - not Linux
        pass
    return 0.0


def peak_rss_mb() -> float:
    """Peak resident set of this process, in megabytes."""
    # `resource` is POSIX-only: importing it at module level made the whole
    # Windows suite fail at collection, before a single test ran. The import
    # lives here so the module imports anywhere and only the measurement that
    # needs it asks for it.
    import resource

    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0


def _execute(op: str, workload: Workload, options: dict[str, Any]) -> dict[str, Any]:
    """Run one operation in this process and return its measurement."""
    function = OPS[op]
    accepted = inspect.signature(function).parameters
    options = {name: value for name, value in options.items() if name in accepted}
    started = time.perf_counter()
    result = function(workload, **options)
    result.setdefault("seconds", time.perf_counter() - started)
    result["peak_rss_mb"] = round(peak_rss_mb(), 1)
    return result


def _child(op: str, dataset: Path, options: dict[str, Any], repeats: int) -> int:
    """Entry point of the measured process: run, repeat, print JSON."""
    workload = Workload(root=dataset)
    runs: list[dict[str, Any]] = []
    error = ""
    for _ in range(max(1, repeats)):
        try:
            runs.append(_execute(op, workload, options))
        except (ImportError, AttributeError, TypeError) as exc:
            error = f"{type(exc).__name__}: {exc}"
            break
    payload: dict[str, Any] = {"op": op, "runs": runs, "error": error}
    if runs:
        best = min(runs, key=lambda run: float(run["seconds"]))
        payload["seconds"] = round(float(best["seconds"]), 4)
        payload["rows"] = int(best.get("rows", 0))
        payload["details"] = best.get("details", {})
        payload["peak_rss_mb"] = round(max(float(run.get("peak_rss_mb", 0.0)) for run in runs), 1)
        payload["repeats"] = len(runs)
    print(json.dumps(payload))
    return 0 if runs else 1


def _measure(
    op: str,
    dataset: Path,
    options: dict[str, Any],
    *,
    repeats: int,
    rss_limit_mb: int,
    timeout: float,
) -> dict[str, Any]:
    """Run one operation in a child process under a resident-set ceiling."""
    import psutil

    command = [
        sys.executable,
        "-m",
        "benchmarks.run",
        "--in-process",
        "--op",
        op,
        "--dataset",
        str(dataset),
        "--repeats",
        str(repeats),
        "--options",
        json.dumps(options),
    ]
    environment = dict(os.environ)
    environment.setdefault("QT_QPA_PLATFORM", "offscreen")
    environment.setdefault("PYTHONPATH", str(Path(__file__).resolve().parents[1] / "src"))
    started = time.perf_counter()
    child = subprocess.Popen(
        command,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=environment,
        cwd=str(Path(__file__).resolve().parents[1]),
    )
    peak = 0.0
    killed = False
    process = psutil.Process(child.pid)
    while child.poll() is None:
        try:
            peak = max(peak, process.memory_info().rss / (1024.0 * 1024.0))
        except psutil.Error:  # pragma: no cover - the child exited between calls
            break
        if peak > rss_limit_mb:
            killed = True
            child.kill()
            break
        if time.perf_counter() - started > timeout:
            killed = True
            child.kill()
            break
        time.sleep(0.05)
    stdout, stderr = child.communicate()
    elapsed = time.perf_counter() - started
    if killed:
        return {
            "op": op,
            "outcome": "killed",
            "reason": f"resident set passed {rss_limit_mb} MB after {elapsed:.1f}s",
            "peak_rss_mb": round(peak, 1),
            "wall_seconds": round(elapsed, 2),
        }
    text = stdout.decode("utf-8", "replace").strip().splitlines()
    payload: dict[str, Any] = {}
    if text:
        try:
            payload = json.loads(text[-1])
        except json.JSONDecodeError:
            payload = {}
    if not payload.get("runs"):
        return {
            "op": op,
            "outcome": "unavailable",
            "reason": payload.get("error") or stderr.decode("utf-8", "replace")[-400:],
            "peak_rss_mb": round(peak, 1),
            "wall_seconds": round(elapsed, 2),
        }
    payload["outcome"] = "ok"
    payload["peak_rss_mb"] = round(max(peak, float(payload.get("peak_rss_mb", 0.0))), 1)
    payload["wall_seconds"] = round(elapsed, 2)
    return payload


def main() -> int:
    """Run the operations named on the command line."""
    parser = argparse.ArgumentParser(description="measure the ten-million-row paths")
    parser.add_argument("--dataset", default="/tmp/omni-perf")
    parser.add_argument("--op", default="all")
    parser.add_argument("--source", default="", help="csv | parquet | store | csv-store")
    parser.add_argument("--repeats", type=int, default=0)
    parser.add_argument("--rss-limit-mb", type=int, default=DEFAULT_RSS_LIMIT_MB)
    parser.add_argument("--timeout", type=float, default=900.0)
    parser.add_argument("--label", default="")
    parser.add_argument("--json-out", default="")
    parser.add_argument("--in-process", action="store_true")
    parser.add_argument("--options", default="{}")
    parser.add_argument(
        "--stream-export", action="store_true", help="export through the streaming writer"
    )
    parser.add_argument("--list", action="store_true")
    args = parser.parse_args()

    if args.list:
        print("\n".join(ORDER))
        return 0

    dataset = Path(args.dataset)
    options: dict[str, Any] = json.loads(args.options)
    if args.source:
        options["source"] = args.source
    if args.stream_export and args.op in ("export_xlsx", "all"):
        options["streaming"] = True

    if args.in_process:
        return _child(args.op, dataset, options, args.repeats or REPEATS.get(args.op, 1))

    if args.op == "all":
        names = [name for name in ORDER if name in OPS]
    else:
        names = [args.op]

    results: list[dict[str, Any]] = []
    for name in names:
        repeats = args.repeats or REPEATS.get(name, 1)
        result = _measure(
            name,
            dataset,
            options,
            repeats=repeats,
            rss_limit_mb=args.rss_limit_mb,
            timeout=args.timeout,
        )
        results.append(result)
        print(
            f"{name:<14} {result.get('outcome'):<12} "
            f"{str(result.get('seconds', '-')):>9} s  "
            f"{str(result.get('peak_rss_mb', '-')):>8} MB  "
            f"{result.get('reason', '')}"
        )
        sys.stdout.flush()

    document = {
        "label": args.label or time.strftime("%Y%m%d-%H%M%S"),
        "machine": machine(),
        "dataset": str(dataset),
        "rss_limit_mb": args.rss_limit_mb,
        "options": options,
        "results": results,
    }
    if args.json_out:
        target = Path(args.json_out)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(document, indent=2), encoding="utf-8")
        print(f"written: {target}")
    else:
        print(json.dumps(document, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
