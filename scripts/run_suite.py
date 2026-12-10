"""Run the whole suite in chunks and write one status file.

Eight tests were red on the delivered tree and nobody saw them: one of them said
in words that the home screen's cards are never fed. A red test nobody runs is
worse than no test, because it makes everyone believe there is cover. So the
suite is not something to remember to run: it writes ``suite-status.json``, the
file that ships with the build, and it says how many tests were collected, how
many of each outcome there were, and the name of every test that did not pass.

It runs in chunks because the slow interface tests take minutes and a run has to
survive being interrupted: each chunk's result is written before the next starts,
so ``--resume`` continues where the last run stopped.

Usage:
    python scripts/run_suite.py --root . --status suite-status.json
    python scripts/run_suite.py --resume --budget-seconds 90
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

STATUS_FORMAT = 1

#: Why a test is allowed to be skipped, by the module it lives in. A skip with no
#: reason here is a test that quietly stopped running.
SKIP_REASONS: dict[str, str] = {
    "tests.test_connectors_integration": ("محتاجين قاعدة بيانات حقيقية مش موجودة في بيئة التشغيل"),
}


def _commit(root: Path) -> str:
    """The commit this run measured, so a number is never detached from a tree."""
    try:
        done = subprocess.run(
            ["git", "-C", str(root), "rev-parse", "--short", "HEAD"],
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError:
        return ""
    return done.stdout.strip()


def _chunks(root: Path, count: int) -> list[list[str]]:
    """The test files, split into chunks of roughly equal file count.

    Files, not tests: the count per file is only known after a run, and a chunk
    that holds one slow interface file has to be its own chunk anyway.
    """
    files = sorted(
        path.relative_to(root).as_posix() for path in (root / "tests").rglob("test_*.py")
    )
    buckets: list[list[str]] = [[] for _ in range(max(1, count))]
    for position, name in enumerate(files):
        buckets[position % len(buckets)].append(name)
    return [bucket for bucket in buckets if bucket]


def _run_chunk(root: Path, chunk: list[str], report: Path) -> dict[str, Any]:
    """Run one chunk and hand back its outcomes, by name."""
    command = [
        sys.executable,
        "-m",
        "pytest",
        *chunk,
        "-q",
        "--tb=no",
        "-p",
        "no:cacheprovider",
        f"--junitxml={report}",
    ]
    if importlib.util.find_spec("pytest_timeout") is not None:
        # One hung test must not hide the rest of the run: with no per-test clock
        # a single frozen window stopped a suite at 90% and the last 10% was
        # never measured. The thread method interrupts the test instead of
        # killing the process, so the chunk still reports every other outcome.
        command += ["--timeout=180", "--timeout-method=thread"]
    started = time.perf_counter()
    done = subprocess.run(command, cwd=str(root), capture_output=True, text=True, check=False)
    elapsed = round(time.perf_counter() - started, 2)
    outcomes: list[dict[str, str]] = []
    collected = 0
    if report.is_file():
        tree = ET.parse(report)  # noqa: S314 - the report is this suite's own output
        for case in tree.iter("testcase"):
            collected += 1
            name = f"{case.get('classname', '')}::{case.get('name', '')}"
            outcome = "passed"
            for child in case:
                tag = child.tag
                if tag == "failure":
                    outcome = "failed"
                elif tag == "error":
                    outcome = "error"
                elif tag == "skipped":
                    kind = (child.get("type") or "").lower()
                    outcome = "xfailed" if "xfail" in kind else "skipped"
            outcomes.append({"test": name, "outcome": outcome})
        report.unlink(missing_ok=True)
    else:
        outcomes.append({"test": " | ".join(chunk), "outcome": "no report"})
    return {
        "files": len(chunk),
        "collected": collected,
        "duration_s": elapsed,
        "exit_code": done.returncode,
        "outcomes": outcomes,
        "tail": done.stdout.strip().splitlines()[-1:] if done.stdout.strip() else [],
    }


def _tally(chunks: list[dict[str, Any]]) -> dict[str, Any]:
    """One set of numbers from every chunk that has run."""
    counts = {"passed": 0, "failed": 0, "error": 0, "skipped": 0, "xfailed": 0, "xpassed": 0}
    not_passing: list[dict[str, str]] = []
    collected = 0
    for chunk in chunks:
        for outcome in chunk["outcomes"]:
            collected += 1
            kind = outcome["outcome"]
            counts[kind] = counts.get(kind, 0) + 1
            if kind != "passed":
                module = outcome["test"].split("::")[0]
                reason = SKIP_REASONS.get(module, "")
                not_passing.append({**outcome, "reason": reason} if reason else outcome)
    return {"collected": collected, **counts, "not_passing": not_passing}


def main() -> int:
    """Run what has not run yet, and write the status file."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=".")
    parser.add_argument("--status", default="suite-status.json")
    parser.add_argument("--chunks", type=int, default=20)
    parser.add_argument("--budget-seconds", type=float, default=0.0)
    parser.add_argument("--resume", action="store_true")
    arguments = parser.parse_args()
    root = Path(arguments.root).resolve()
    status_path = root / arguments.status

    previous: dict[str, Any] = {}
    if arguments.resume and status_path.is_file():
        previous = json.loads(status_path.read_text(encoding="utf-8"))
        if previous.get("commit") != _commit(root):
            # A number from another tree is not this tree's number.
            previous = {}
    done_chunks: list[dict[str, Any]] = list(previous.get("chunks", []))

    plan = _chunks(root, arguments.chunks)
    started = time.perf_counter()
    for index, chunk in enumerate(plan):
        if index < len(done_chunks):
            continue
        if arguments.budget_seconds and time.perf_counter() - started > arguments.budget_seconds:
            break
        done_chunks.append(_run_chunk(root, chunk, root / f".suite-chunk-{index}.xml"))
        payload = {
            "format": STATUS_FORMAT,
            "commit": _commit(root),
            "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "complete": len(done_chunks) == len(plan),
            "chunks_total": len(plan),
            "chunks_done": len(done_chunks),
            **_tally(done_chunks),
            "chunks": done_chunks,
        }
        status_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    payload = json.loads(status_path.read_text(encoding="utf-8"))
    print(
        f"{payload['commit']}: collected {payload['collected']} · passed {payload['passed']} · "
        f"failed {payload['failed']} · error {payload['error']} · skipped {payload['skipped']} · "
        f"chunks {payload['chunks_done']}/{payload['chunks_total']} · complete {payload['complete']}"
    )
    for item in payload["not_passing"]:
        print(f"  {item['outcome']:9s} {item['test']}")
    return 0 if payload["complete"] and payload["failed"] == 0 and payload["error"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
