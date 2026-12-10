"""الـrunner اللي صاحبه اتمسح ما يرميش استثناء من الـthread.

`WA_DeleteOnClose` بيمسح النافذة، والـ`TaskRunner` بيتمسح معاها، والـthread لسه
شغال بيرمي `progress`/`failed` على كائن C++ اتشال → `RuntimeError: Signal source
has been deleted` جوه الـthread. على ويندوز ده كان بيمنع ديالوج الخطأ إنه يظهر
أصلاً، وبيسيب thread حي يلوّث الاختبار اللي بعده.
"""

from __future__ import annotations

import os
import subprocess
import sys
import threading
from pathlib import Path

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


PROBE = """
import threading

import shiboken6
from PySide6.QtCore import QObject
from PySide6.QtWidgets import QApplication

from omni.ui.jobs import TaskRunner

app = QApplication.instance() or QApplication([])
for iteration in range(300):
    owner = QObject()
    runner = TaskRunner(owner)
    stop = threading.Event()

    def work(report, _cancel, stop=stop):
        # the job keeps reporting while the window closes under it
        while not stop.is_set():
            report(50)

    runner.start(work)
    for _ in range(20):
        app.processEvents()
    shiboken6.delete(owner)
    stop.set()
    runner.wait(2.0)
print("OK", iteration + 1)
"""


def test_a_report_from_a_runner_deleted_between_check_and_emit_does_not_crash() -> None:
    """الفحص والـemit بينهم نافذة: الكائن بيتحذف فيها، والعملية كلها كانت بتقع.

    A segfault cannot be caught by ``except RuntimeError``, so this is proved in
    a child process: the child deletes the runner inside the validity check and
    then reports. If the emit touches the destroyed object the child dies on
    SIGSEGV (return code -11); with the signals held on an object no window owns
    it prints OK and exits 0.
    """
    root = Path(__file__).resolve().parents[1]
    environment = dict(os.environ)
    environment["PYTHONPATH"] = str(root / "src")
    environment.setdefault("QT_QPA_PLATFORM", "offscreen")
    completed = subprocess.run(  # noqa: S603 - the child runs this test's own script
        [sys.executable, "-c", PROBE],
        capture_output=True,
        text=True,
        timeout=120,
        cwd=root,
        env=environment,
        check=False,
    )
    assert completed.returncode == 0, (
        f"the child died with {completed.returncode}: {completed.stderr[-800:]}"
    )
    assert "OK 300" in completed.stdout, completed.stdout
