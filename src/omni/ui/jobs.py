"""Long work off the interface thread, with a cancel that actually stops it."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from typing import Any

import shiboken6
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

    def _emit(self, signal: Signal, *arguments: Any) -> None:
        """Emit unless the C++ object behind this runner is already gone.

        A runner parented to a window dies with that window. ``WA_DeleteOnClose``
        makes that happen while a job is still running, and a signal emitted on a
        deleted object raises ``RuntimeError: Signal source has been deleted``
        inside the worker thread - which on Windows swallowed the dialog that
        tells the user why the file did not open, and left the thread alive to
        poison the next test. A runner whose owner is gone has nobody left to
        tell, so the report is dropped instead of raising.
        """
        try:
            if not shiboken6.isValid(self):
                return
            signal.emit(*arguments)
        except RuntimeError:
            return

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
        self._emit(self.started)

        def report(percent: int) -> None:
            self._emit(self.progress, max(0, min(100, int(percent))))

        def should_cancel() -> bool:
            return self._cancel.is_set()

        def body() -> None:
            try:
                value = work(report, should_cancel)
            except JobCancelledError:
                self._emit(self.cancelled)
            except Exception as error:
                self.error = f"{type(error).__name__}: {error}"
                self._emit(self.failed, self.error)
            else:
                if self._cancel.is_set():
                    self._emit(self.cancelled)
                else:
                    self.result = value
                    self._emit(self.finished, value)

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
