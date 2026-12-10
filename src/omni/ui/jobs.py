"""Long work off the interface thread, with a cancel that actually stops it."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QObject, Signal

__all__ = ["JobCancelledError", "TaskRunner"]


class JobCancelledError(Exception):
    """Raised inside a job when the reader asked it to stop."""


class _Signals(QObject):
    """The runner's signals, on an object no window owns.

    A runner is parented to the window it reports to, so closing that window
    deletes the C++ object while a job may still be running. Emitting on the
    runner then reads freed memory: checking ``shiboken6.isValid`` and emitting
    afterwards is a race, and a segfault is not a ``RuntimeError``, so the old
    guard could not hold. The worker emits here instead. This object has no
    parent and is owned by the Python runner, so it outlives the window, and Qt
    drops the runner's own signals when the runner is destroyed.
    """

    progress = Signal(int)
    finished = Signal(object)
    failed = Signal(str)
    cancelled = Signal()
    started = Signal()


class TaskRunner(QObject):
    """Runs one callable on a worker thread and reports what it did."""

    progress = Signal(int)
    finished = Signal(object)
    failed = Signal(str)
    cancelled = Signal()
    started = Signal()

    def __init__(self, parent: Any = None) -> None:
        """Start idle, with nothing to cancel."""
        super().__init__(parent)
        self._hub = _Signals()
        self._hub.started.connect(self.started)
        self._hub.progress.connect(self.progress)
        self._hub.finished.connect(self.finished)
        self._hub.failed.connect(self.failed)
        self._hub.cancelled.connect(self.cancelled)
        self._cancel = threading.Event()
        self._thread: threading.Thread | None = None
        self.result: Any = None
        self.error: str | None = None

    def _emit(self, name: str, *arguments: Any) -> None:
        """Report on the hub, which no window can delete under the worker.

        The runner itself may already be gone - its window closed mid-job - so
        nothing here touches it. ``self._hub`` is held by Python and its signals
        are connected to the runner's; Qt drops those connections when the
        runner is destroyed, so a report after that is a quiet no-op.
        """
        signal = getattr(self._hub, name, None)
        if signal is None:
            return
        signal.emit(*arguments)

    def is_running(self) -> bool:
        """Whether a job is on its way."""
        return self._thread is not None and self._thread.is_alive()

    def start(
        self,
        work: Callable[[Callable[[int], None], Callable[[], bool]], Any],
    ) -> bool:
        """Run ``work``; it gets a progress reporter and a cancel check."""
        if self.is_running():
            return False
        self._cancel.clear()
        self.result = None
        self.error = None
        self._emit("started")

        def report(percent: int) -> None:
            self._emit("progress", max(0, min(100, int(percent))))

        def should_cancel() -> bool:
            return self._cancel.is_set()

        def body() -> None:
            try:
                value = work(report, should_cancel)
            except JobCancelledError:
                self._emit("cancelled")
            except Exception as error:
                self.error = f"{type(error).__name__}: {error}"
                self._emit("failed", self.error)
            else:
                if self._cancel.is_set():
                    self._emit("cancelled")
                else:
                    self.result = value
                    self._emit("finished", value)

        self._thread = threading.Thread(target=body, name="omni-task", daemon=True)
        self._thread.start()
        return True

    def cancel(self) -> None:
        """Ask the job to stop at its next check."""
        self._cancel.set()

    def wait(self, timeout: float = 5.0) -> bool:
        """Block until the job ends; returns False on timeout."""
        if self._thread is None:
            return True
        self._thread.join(timeout)
        return not self._thread.is_alive()


def count_steps(steps: int, *, delay: float = 0.005) -> Callable[..., int]:
    """A demo job: count to ``steps``, reporting as it goes and honouring cancel."""

    def work(report: Callable[[int], None], should_cancel: Callable[[], bool]) -> int:
        done = 0
        for step in range(steps):
            if should_cancel():
                raise JobCancelledError
            time.sleep(delay)
            done = step + 1
            report(int(done / steps * 100))
        return done

    return work
