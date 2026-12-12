"""The 24-hour soak is scheduled where it can finish, and cannot be shortened.

A hosted runner stops a job at six hours, so a 24-hour soak can only run on a
self-hosted runner. The job is gated on ``vars.OMNI_SOAK_RUNNER`` for the same
reason ``security.yml`` gates CodeQL: a job that waits for a runner nobody
registered fails a day later and reads as a product failure, not a setup gap.

Every number here is load-bearing. Shortening ``--seconds 86400`` turns the
24-hour soak into a shorter one while the job keeps its name, and a
``timeout-minutes`` under 1440 cuts the run in half, so both are asserted.
"""

from __future__ import annotations

from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")

WORKFLOW = Path(__file__).resolve().parents[1] / ".github" / "workflows" / "nightly.yml"


def _document() -> dict:
    return yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))


def _crons(document: dict) -> set[str]:
    """Every cron the file listens to, read the way GitHub reads it."""
    block = document.get("on", document.get(True))
    return {entry["cron"] for entry in block.get("schedule", [])}


def _run_commands(job: dict) -> list[str]:
    return [step.get("run", "") for step in job.get("steps", [])]


def test_the_nightly_clock_is_unchanged() -> None:
    assert "17 2 * * *" in _crons(_document())


def test_the_soak_has_its_own_weekly_clock() -> None:
    """The 24-hour run is weekly, not nightly: one night in seven, not every night."""
    assert "23 3 * * 6" in _crons(_document())


def test_a_ten_minute_soak_proves_the_harness_on_a_hosted_runner() -> None:
    job = _document()["jobs"]["soak-smoke"]
    assert job["runs-on"] == "ubuntu-latest"
    assert job["timeout-minutes"] <= 20
    command = " ".join(_run_commands(job))
    assert "scripts/soak.py" in command
    assert "--seconds 600" in command


def test_the_twenty_four_hour_soak_runs_somewhere_it_can_finish() -> None:
    job = _document()["jobs"]["soak-24h"]
    runners = job["runs-on"]
    assert "self-hosted" in runners, "a hosted runner stops the job at six hours"
    command = " ".join(_run_commands(job))
    assert "--seconds 86400" in command, "twenty-four hours, not a shorter run with the same name"


def test_the_timeout_covers_a_full_day_and_is_still_bounded() -> None:
    timeout = _document()["jobs"]["soak-24h"]["timeout-minutes"]
    assert 1440 <= timeout <= 1560, f"timeout {timeout} does not cover 24 hours, or is unbounded"


def test_nothing_queues_until_the_runner_exists() -> None:
    """Without the gate, a missing runner holds the job and fails it a day later."""
    condition = _document()["jobs"]["soak-24h"]["if"]
    assert "vars.OMNI_SOAK_RUNNER" in condition


def test_one_soak_at_a_time() -> None:
    """A second weekly run must not start while the first is still going."""
    concurrency = _document()["jobs"]["soak-24h"]["concurrency"]
    assert concurrency["group"] == "soak-24h"
    assert concurrency["cancel-in-progress"] is False
