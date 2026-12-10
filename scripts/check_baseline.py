#!/usr/bin/env python3
"""Fail on missing golden files, lost Windows tests or measured regressions."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RESULT = re.compile(
    r"^(?:\S+\s+)?(tests[/\\].*?)\s+(PASSED|SKIPPED|XFAIL|FAILED|XPASS)(?:\s|$)",
    re.MULTILINE,
)


def nodes(text: str) -> dict[str, str]:
    """Read pytest verbose outcomes and normalize only the test file path."""
    found: dict[str, str] = {}
    for name, status in RESULT.findall(text):
        path, sep, item = name.partition("::")
        found[path.replace("\\", "/") + sep + item] = status
    return found


def test_errors(expected: dict[str, str], observed: dict[str, str]) -> list[str]:
    """A new test cannot replace an old one; a passing test cannot become skipped."""
    errors = [f"Missing test: {name}" for name in sorted(expected.keys() - observed.keys())]
    for name, status in sorted(observed.items()):
        if status in {"FAILED", "XPASS"}:
            errors.append(f"{status}: {name}")
        if name in expected and expected[name] != status and status != "PASSED":
            errors.append(f"Outcome regressed: {name}: {expected[name]} -> {status}")
    minimum = Counter(expected.values())["PASSED"]
    if Counter(observed.values())["PASSED"] < minimum:
        errors.append(f"Passed count fell below {minimum}")
    return errors


def benchmark_errors(gates: list[dict], result: dict) -> list[str]:
    """Require matching machine/data IDs and finite measurements for every active gate."""
    errors = []
    for gate in gates:
        key = gate["metric"]
        value = result.get("metrics", {}).get(key)
        matches = all(result.get(field) == gate[field] for field in ("machine_id", "data_id"))
        if not matches or type(value) not in {int, float} or not math.isfinite(value):
            errors.append(f"Missing comparable benchmark: {key}")
        elif value > gate["maximum"]:
            errors.append(f"Benchmark {key}: {value} exceeds {gate['maximum']}")
    return errors


def main() -> int:
    """Check tracked golden bytes and any supplied CI evidence."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--job", choices=("suite-windows", "ui-windows"))
    parser.add_argument("--test-log", type=Path, nargs="+")
    parser.add_argument("--benchmark-result", type=Path)
    args = parser.parse_args()
    if bool(args.job) != bool(args.test_log):
        parser.error("--job and --test-log must be supplied together")
    base = json.loads((ROOT / "tests/BASELINE.json").read_text(encoding="utf-8"))
    errors = []
    for name, digest in base["goldens"].items():
        p = ROOT / name
        if not p.is_file() or hashlib.sha256(p.read_bytes()).hexdigest() != digest:
            errors.append(f"Missing or changed golden: {name}")
    if args.job:
        expected = json.loads(
            (ROOT / "tests/baseline-windows-nodes.json").read_text(encoding="utf-8")
        )[args.job]
        observed = {}
        for log in args.test_log:
            text = log.read_text(encoding="utf-8-sig", errors="replace")
            if not re.search(r"^.*=+ \d+ (?:passed|failed|skipped).* =+\s*$", text, re.MULTILINE):
                errors.append(f"No complete pytest summary: {log}")
            observed.update(nodes(text))
        errors.extend(test_errors(expected, observed))
    gates = base["benchmarks"]["gates"]
    if gates or args.benchmark_result:
        result = (
            json.loads(args.benchmark_result.read_text(encoding="utf-8-sig"))
            if args.benchmark_result
            else {}
        )
        errors.extend(benchmark_errors(gates, result))
    else:
        print("Reference-machine benchmarks: not measured; no active benchmark threshold")
    for error in errors:
        print(error)
    return int(bool(errors))


if __name__ == "__main__":
    raise SystemExit(main())
