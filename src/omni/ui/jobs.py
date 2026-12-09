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
        self._cancel = threading.Event()
        self._thread: threading.Thread | None = None
        self.result: Any = None
        self.error: str | None = None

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
        self.started.emit()

        def report(percent: int) -> None:
            self.progress.emit(max(0, min(100, int(percent))))

        def should_cancel() -> bool:
            return self._cancel.is_set()

        def body() -> None:
            try:
                value = work(report, should_cancel)
            except JobCancelledError:
                self.cancelled.emit()
            except Exception as error:
                self.error = f"{type(error).__name__}: {error}"
                self.failed.emit(self.error)
            else:
                if self._cancel.is_set():
                    self.cancelled.emit()
                else:
                    self.result = value
                    self.finished.emit(value)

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
