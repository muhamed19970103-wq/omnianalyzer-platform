"""Write COMMIT from git, and hold it to the commit the run is building.

COMMIT used to be written by hand, so it named whichever build last touched it
and every archive carried a stale sha. It is generated now, and the run stops if
the file does not name the commit this run checked out.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COMMIT = ROOT / "COMMIT"


def git(*args: str) -> str:
    done = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=True)
    return done.stdout.strip()


def write() -> int:
    sha = git("rev-parse", "HEAD")
    short = git("rev-parse", "--short", "HEAD")
    oneline = git("log", "-1", "--format=%s", "HEAD")
    COMMIT.write_text(f"sha: {sha}\nshort: {short}\noneline: {oneline}\n", encoding="utf-8")
    print(f"COMMIT: wrote {short} ({sha})")
    return 0


def stamped_sha() -> str:
    if not COMMIT.is_file():
        return ""
    for line in COMMIT.read_text(encoding="utf-8").splitlines():
        if line.startswith("sha:"):
            return line.split(":", 1)[1].strip().lower()
    return ""


def check() -> int:
    expected = (os.environ.get("GITHUB_SHA") or "").strip().lower()
    if not expected:
        print("COMMIT: FAILED - GITHUB_SHA is not set, so there is nothing to hold the stamp to")
        return 1
    if not COMMIT.is_file():
        print(
            "COMMIT: FAILED - COMMIT is missing, so nothing names the commit this archive came from"
        )
        return 1
    stamped = stamped_sha()
    if not stamped:
        print("COMMIT: FAILED - COMMIT carries no sha: line")
        return 1
    if stamped != expected:
        print(f"COMMIT: FAILED - COMMIT says {stamped} but this run built {expected}")
        return 1
    print(f"COMMIT: ok - COMMIT names {expected}, the commit this run built")
    return 0


def main() -> int:
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    if mode == "--write":
        return write()
    if mode == "--check":
        return check()
    print("usage: commit_stamp.py --write|--check")
    return 2


if __name__ == "__main__":
    sys.exit(main())
