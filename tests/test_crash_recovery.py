"""Crash-recovery tests that kill a real process mid-write.

Nothing here is simulated in-process: each test starts a child Python process
that writes a project, kills it with ``SIGKILL`` at the moment the write is in
flight, and then proves from the parent that the project on disk is consistent.
"""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import pyarrow as pa
import pytest

from omni.storage.project import Project

ROOT = Path(__file__).resolve().parents[1]
CHILD = """
import sys, time
from pathlib import Path
import pyarrow as pa
from omni.storage.project import Project

root = Path(sys.argv[1])
mode = sys.argv[2]

if mode == "loop":
    project = Project.open(root)
    dataset = sys.argv[3]
    version = 0
    while True:
        version += 1
        table = pa.table({
            "id": pa.array(range(2000), type=pa.int64()),
            "total": pa.array([version] * 2000, type=pa.int64()),
        })
        project.commit_table(dataset, table, operation_id=f"op-{version}")
        print(version, flush=True)
elif mode == "midcommit":
    project = Project.open(root)
    dataset = sys.argv[3]
    project._journal("commit_begin", dataset_id=dataset, rows=2000)
    print("begun", flush=True)
    time.sleep(60)
"""


def _start(root: Path, mode: str, dataset: str) -> subprocess.Popen[str]:
    return subprocess.Popen(  # noqa: S603 - fixed argv, no shell
        [sys.executable, "-c", CHILD, str(root), mode, dataset],
        cwd=str(ROOT),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env={**os.environ, "PYTHONPATH": str(ROOT / "src")},
    )


def _kill(process: subprocess.Popen[str]) -> str:
    process.send_signal(signal.SIGKILL)
    try:
        out, _err = process.communicate(timeout=30)
    except subprocess.TimeoutExpired:  # pragma: no cover - defensive
        process.kill()
        out, _err = process.communicate()
    assert process.returncode != 0, "the child must have been killed"
    return out


@pytest.mark.skipif(os.name == "nt", reason="SIGKILL semantics are POSIX")
def test_kill_during_commit_loop_leaves_a_consistent_project(tmp_path: Path) -> None:
    root = tmp_path / "crashy"
    project = Project.create(root, "crash test")
    dataset = project.versions.create_dataset("sales")
    project.close()

    child = _start(root, "loop", dataset)
    deadline = time.monotonic() + 20
    committed = 0
    assert child.stdout is not None
    while committed < 3 and time.monotonic() < deadline:
        line = child.stdout.readline()
        if not line:
            break
        committed += 1
    _kill(child)

    reopened = Project.open(root)
    integrity = reopened.catalog.integrity_check()
    assert integrity == "ok"
    versions = reopened.versions.history(dataset)
    assert len(versions) >= committed, "every version the child reported must exist"
    for version in versions:
        table = reopened.versions.materialise(version)
        assert table.num_rows == 2000
        assert set(table.column("total").to_pylist()) == {version.version}
    next_version = reopened.commit_table(
        dataset,
        pa.table({"id": pa.array([1], type=pa.int64()), "total": pa.array([99], type=pa.int64())}),
    )
    assert next_version.version == len(versions) + 1
    reopened.close()


@pytest.mark.skipif(os.name == "nt", reason="SIGKILL semantics are POSIX")
def test_kill_inside_a_commit_is_reported_not_hidden(tmp_path: Path) -> None:
    root = tmp_path / "midcommit"
    project = Project.create(root, "mid commit")
    dataset = project.versions.create_dataset("sales")
    project.commit_table(
        dataset,
        pa.table({"id": pa.array([1], type=pa.int64()), "total": pa.array([1], type=pa.int64())}),
    )
    before = len(project.versions.history(dataset))
    project.close()

    child = _start(root, "midcommit", dataset)
    assert child.stdout is not None
    assert child.stdout.readline().strip() == "begun"
    _kill(child)

    reopened = Project.open(root)
    assert reopened.recovery.recovered is True
    assert reopened.recovery.incomplete_commits == 1
    assert reopened.recovery.catalog_integrity == "ok"
    after = len(reopened.versions.history(dataset))
    assert after == before, "an interrupted commit must not add a version row"
    assert any("interrupted" in note for note in reopened.recovery.notes)
    repaired = reopened.commit_table(
        dataset,
        pa.table({"id": pa.array([2], type=pa.int64()), "total": pa.array([2], type=pa.int64())}),
    )
    assert repaired.version == before + 1
    reopened.close()
