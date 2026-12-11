"""A soak run: repeat one pytest file and require the peak memory not to climb.

Three identical passes prove the file is repeatable; they do not show whether
the process grows. This runs the file again and again for a fixed time, each
pass in its own interpreter, and reads the peak resident set size the child
reports for itself. The last pass may not sit more than a tolerance above the
first: a climb is a leak in the product, not a slow test.

Usage: python scripts/soak.py [--seconds 600] [--min-passes 3] [--tolerance 0.10]
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time

TARGET = "tests/test_profile_run.py"
MARKER = "SOAK "
CHILD = (
    "import json, resource, sys, pytest;"
    f" rc = pytest.main(['-q', '{TARGET}', '-p', 'no:cacheprovider']);"
    " print('SOAK ' + json.dumps({'rc': int(rc),"
    " 'maxrss_kb': resource.getrusage(resource.RUSAGE_SELF).ru_maxrss}), flush=True)"
)


def one_pass() -> tuple[int, int]:
    """Run one pass in its own interpreter; return (exit code, peak RSS in KiB)."""
    finished = subprocess.run(
        [sys.executable, "-c", CHILD], capture_output=True, text=True, check=False
    )
    for line in reversed(finished.stdout.splitlines()):
        if line.startswith(MARKER):
            report = json.loads(line[len(MARKER) :])
            return int(report["rc"]), int(report["maxrss_kb"])
    raise SystemExit(f"a pass printed no {MARKER.strip()} line:\n{finished.stdout[-2000:]}")


def main() -> int:
    """Repeat the target until the time is spent, then compare the peak memory."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seconds", type=float, default=600.0)
    parser.add_argument("--min-passes", type=int, default=3)
    parser.add_argument("--tolerance", type=float, default=0.10)
    options = parser.parse_args()

    started = time.monotonic()
    peaks: list[int] = []
    while True:
        index = len(peaks) + 1
        code, peak = one_pass()
        peaks.append(peak)
        elapsed = time.monotonic() - started
        print(f"pass {index}: exit={code} peak_rss={peak} KiB elapsed={elapsed:.1f}s", flush=True)
        if code != 0:
            print(f"pass {index} failed with exit {code}", file=sys.stderr)
            return 1
        if elapsed >= options.seconds and len(peaks) >= options.min_passes:
            break

    first, last = peaks[0], peaks[-1]
    growth = (last - first) / first if first else 0.0
    print(f"passes={len(peaks)} first={first} KiB last={last} KiB growth={growth:.1%}")
    if growth > options.tolerance:
        print(
            f"peak memory climbed {growth:.1%} over {len(peaks)} passes "
            f"({first} -> {last} KiB, tolerance {options.tolerance:.0%}): "
            "that is a leak, not a slow test",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
