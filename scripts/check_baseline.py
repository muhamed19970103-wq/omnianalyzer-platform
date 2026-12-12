#!/usr/bin/env python3
"""Fail on missing golden files, lost Windows tests or measured regressions."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import subprocess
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


def provenance_errors(base: dict, *, shallow: bool | None = None) -> list[str]:
    """كل رقم في البيزلاين له معنى: الكوميت اللي الرن جرّبه، والرأس، والرن اللي اتقرا منه.

    `source_commit` هو اللي الرن قاسه فعلاً، و`nodes_from_run` هو الرن اللي قائمة
    الاختبارات اتقرت من لوجه، و`head_commit`/`head_run` هما الرأس اللي البيزلاين
    ده بيوصفه. الكوميت اللي بيحدّث الملف بيبقى **بعد** الرن دايماً، فمستحيل
    `head_commit` يساوي الـHEAD لحظة الكتابة؛ اللي بيتأكد منه هنا إن الاتنين
    موجودين في الريبو، وإن الرأس الحالي هو `head_commit` أو ابنه — يعني
    البيزلاين بيتكلم عن شجرة دي فعلاً، ومفيش رقم معلّق في الهوا.
    """
    errors: list[str] = []
    for field in ("source_commit", "head_commit", "nodes_from_run", "head_run"):
        if not str(base.get(field, "")).strip():
            errors.append(f"BASELINE.json carries no {field}")
    if errors:
        return errors
    # A CI checkout is shallow (fetch-depth 1): the commits the baseline names are
    # simply not in the clone, and «not found» there means «not fetched», not «not
    # real». Demanding ancestry from a shallow clone fails every run for a reason
    # that has nothing to do with the code.
    if _is_shallow() if shallow is None else shallow:
        return errors
    for field in ("source_commit", "head_commit"):
        if not _git_ok("cat-file", "-e", f"{base[field]}^{{commit}}"):
            errors.append(
                f"BASELINE.json {field} {base[field]!r} is not a commit in this repository"
            )
    head = _git("rev-parse", "HEAD")
    carried = {sha[: len(base["head_commit"])] for sha in _git("rev-list", "HEAD").split()}
    if head and base["head_commit"] not in carried | {head[: len(base["head_commit"])]}:
        errors.append(
            f"BASELINE.json head_commit {base['head_commit']!r} is not on the way to HEAD {head[:7]}"
        )
    return errors


def _is_shallow() -> bool:
    """True when this clone has no history to walk (a CI checkout, usually)."""
    return _git("rev-parse", "--is-shallow-repository") == "true" or not _git("rev-list", "HEAD")


def _git_ok(*arguments: str) -> bool:
    """True when git ran and succeeded; the exit code is the answer, not the output."""
    return _run_git(*arguments)[0]


def _git(*arguments: str) -> str:
    """A git query from the repository root; empty when git is not available."""
    return _run_git(*arguments)[1]


def _run_git(*arguments: str) -> tuple[bool, str]:
    """Whether git succeeded, and its stdout when it did."""
    try:
        finished = subprocess.run(
            ["git", *arguments],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
            timeout=30,
        )
    except (OSError, subprocess.SubprocessError):
        return False, ""
    return finished.returncode == 0, finished.stdout.strip()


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
    errors = provenance_errors(base)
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
