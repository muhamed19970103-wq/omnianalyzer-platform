"""A batch of 1000 real files, failure isolation, and the schedule clock."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from omni.batch import Schedule, due, mark_ran, run_batch

FILES = 1000


@pytest.fixture(scope="module")
def thousand(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A folder of 1000 distinct CSVs, 3 of them broken on purpose."""
    root = tmp_path_factory.mktemp("batch")
    for index in range(FILES):
        rows = "\n".join(f"{index + row},{row * 3}" for row in range(5))
        (root / f"f{index:04d}.csv").write_text(f"id,amount\n{rows}\n", encoding="utf-8")
    for index in (10, 500, 999):
        (root / f"f{index:04d}.csv").write_bytes(b"")
    return root


def test_a_thousand_files_run_and_the_bad_ones_are_named(thousand: Path, tmp_path: Path) -> None:
    """1000 files: 997 profiled, 3 failed with a reason, none stopping the rest."""
    manifest = tmp_path / "manifest.json"
    result = run_batch(thousand, workers=4, manifest=manifest)
    assert len(result.outcomes) == FILES
    assert result.succeeded == FILES - 3
    assert result.failed == 3
    failed = sorted(item.name for item in result.outcomes if not item.ok)
    assert failed == ["f0010.csv", "f0500.csv", "f0999.csv"]
    assert all(item.error for item in result.outcomes if not item.ok)
    good = [item for item in result.outcomes if item.ok]
    assert all(len(item.sha256) == 64 and item.rows == 5 for item in good)
    assert len({item.sha256 for item in good}) == len(good)
    saved = json.loads(manifest.read_text(encoding="utf-8"))
    assert saved["files"] == FILES
    assert saved["failed"] == 3


def test_outcomes_come_back_in_file_name_order(thousand: Path) -> None:
    """The order does not depend on which worker finished first."""
    result = run_batch(thousand, workers=8)
    names = [item.name for item in result.outcomes]
    assert names == sorted(names)


def test_one_worker_and_many_give_the_same_answer(tmp_path: Path) -> None:
    """Parallelism changes the clock, never the numbers."""
    for index in range(40):
        (tmp_path / f"a{index}.csv").write_text(f"x\n{index}\n{index + 1}\n", encoding="utf-8")
    one = run_batch(tmp_path, workers=1).outcomes
    many = run_batch(tmp_path, workers=6).outcomes
    assert one == many


def test_bad_arguments_are_refused(tmp_path: Path) -> None:
    """A missing folder and a zero worker count are named errors."""
    with pytest.raises(ValueError, match="not a folder"):
        run_batch(tmp_path / "nowhere")
    with pytest.raises(ValueError, match="workers"):
        run_batch(tmp_path, workers=0)


def test_a_schedule_is_due_until_it_runs_then_waits(tmp_path: Path) -> None:
    """Never run means due; after a run it waits the full interval."""
    state = tmp_path / "state.json"
    plan = Schedule(name="nightly", every_minutes=60)
    start = datetime(2026, 12, 8, 1, 0, tzinfo=UTC)
    assert due(plan, state, start)
    mark_ran(plan, state, start)
    assert not due(plan, state, start + timedelta(minutes=59))
    assert due(plan, state, start + timedelta(minutes=60))


def test_schedules_share_a_state_file_without_touching_each_other(tmp_path: Path) -> None:
    """Marking one schedule leaves another still due."""
    state = tmp_path / "state.json"
    first = Schedule(name="a", every_minutes=5)
    second = Schedule(name="b", every_minutes=5)
    now = datetime(2026, 12, 8, 1, 0, tzinfo=UTC)
    mark_ran(first, state, now)
    assert not due(first, state, now)
    assert due(second, state, now)


def test_a_schedule_refuses_a_zero_interval_or_no_name() -> None:
    """An interval below one minute or an empty name is a mistake, not a schedule."""
    with pytest.raises(ValueError, match="every_minutes"):
        Schedule(name="x", every_minutes=0)
    with pytest.raises(ValueError, match="name"):
        Schedule(name=" ", every_minutes=5)
