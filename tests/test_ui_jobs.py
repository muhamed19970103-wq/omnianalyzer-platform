"""Background jobs: they run off the interface thread and stop when asked."""

from __future__ import annotations

import os

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from omni.ui.app import create_app
from omni.ui.jobs import JobCancelledError, TaskRunner, count_steps


@pytest.fixture(scope="module")
def app():
    """One application for the module."""
    return create_app([])


def test_a_job_reports_its_result(app) -> None:
    runner = TaskRunner()
    seen: list[object] = []
    runner.finished.connect(seen.append)
    assert runner.start(count_steps(6, delay=0.001))
    assert runner.wait(5.0)
    app.processEvents()
    assert seen == [6]
    assert runner.result == 6
    assert not runner.is_running()


def test_a_job_can_be_cancelled(app) -> None:
    runner = TaskRunner()
    stopped: list[bool] = []
    runner.cancelled.connect(lambda: stopped.append(True))
    assert runner.start(count_steps(2_000, delay=0.001))
    runner.cancel()
    assert runner.wait(5.0)
    app.processEvents()
    assert stopped == [True]
    assert runner.result is None


def test_a_job_can_fail_and_say_why(app) -> None:
    runner = TaskRunner()
    failures: list[str] = []

    def boom(_report, _should_cancel):  # noqa: ANN202
        raise RuntimeError("المصدر غير متاح")

    runner.failed.connect(failures.append)
    assert runner.start(boom)
    assert runner.wait(5.0)
    app.processEvents()
    assert failures
    assert "المصدر غير متاح" in failures[0]


@pytest.mark.usefixtures("app")
def test_a_second_job_is_refused_while_one_runs() -> None:
    runner = TaskRunner()
    assert runner.start(count_steps(400, delay=0.002))
    assert runner.start(count_steps(2, delay=0.001)) is False
    runner.cancel()
    runner.wait(5.0)


@pytest.mark.usefixtures("app")
def test_cancelling_before_the_first_step_still_stops() -> None:
    runner = TaskRunner()

    def work(_report, should_cancel):  # noqa: ANN202
        if should_cancel():
            raise JobCancelledError
        return "never"

    runner.cancel()
    assert runner.start(work)
    assert runner.wait(5.0)
