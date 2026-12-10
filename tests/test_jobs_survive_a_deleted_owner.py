"""الـrunner اللي صاحبه اتمسح ما يرميش استثناء من الـthread.

`WA_DeleteOnClose` بيمسح النافذة، والـ`TaskRunner` بيتمسح معاها، والـthread لسه
شغال بيرمي `progress`/`failed` على كائن C++ اتشال → `RuntimeError: Signal source
has been deleted` جوه الـthread. على ويندوز ده كان بيمنع ديالوج الخطأ إنه يظهر
أصلاً، وبيسيب thread حي يلوّث الاختبار اللي بعده.
"""

from __future__ import annotations

import threading

import pytest
import shiboken6
from PySide6.QtWidgets import QApplication, QWidget

from omni.ui.jobs import TaskRunner


@pytest.fixture(scope="module")
def application() -> QApplication:
    return QApplication.instance() or QApplication([])


@pytest.mark.usefixtures("application")
def test_a_runner_whose_owner_was_deleted_does_not_raise() -> None:
    """نافذة اتقفلت والتحميل لسه شغال: مفيش استثناء من الـthread."""
    owner = QWidget()
    runner = TaskRunner(owner)
    released = threading.Event()
    entered = threading.Event()
    raised: list[BaseException] = []

    def work(report, _should_cancel) -> None:
        entered.set()
        report(50)
        released.wait(5.0)
        report(100)
        raise ValueError("the file could not be read")

    def record(arguments) -> None:
        raised.append(arguments.exc_value)

    previous = threading.excepthook
    threading.excepthook = record
    try:
        assert runner.start(work) is True
        assert entered.wait(5.0), "the job never started"
        # the window goes away mid-load, exactly as a close does
        shiboken6.delete(owner)
        assert shiboken6.isValid(runner) is False, "the runner outlived its owner"
        released.set()
        assert runner.wait(5.0) is True
    finally:
        threading.excepthook = previous

    assert raised == [], f"the worker thread raised: {raised}"
