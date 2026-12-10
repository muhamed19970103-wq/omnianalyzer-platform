"""Export off the calling thread, with a progress it can show and a cancel that stops it.

A report over a large table is not fast: building it counts every row and
writing it walks every cell. Run on the interface thread, that is a window that
stops repainting and a reader who thinks the program has hung. The exporters
here stay synchronous - a function that writes a file should write it - and this
module runs them on a worker thread so the caller keeps its own thread.

The work is handed in as named steps. Between two steps the job reports its
progress and looks for a cancel, so a cancelled export stops at the next
boundary instead of half a file later.
"""

from __future__ import annotations

import threading
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from omni.reporting.model import Report

__all__ = [
    "ExportCancelledError",
    "ExportJob",
    "export_in_background",
    "write_report_in_background",
]

#: A step is a name a caller can show, and the work it stands for.
Step = tuple[str, Callable[[], Any]]


class ExportCancelledError(RuntimeError):
    """The reader stopped the export before it finished."""


class ExportJob:
    """One export running on its own thread, and what it has done so far."""

    def __init__(self, steps: Sequence[Step]) -> None:
        """Hold the steps; nothing runs until ``start``."""
        if not steps:
            raise ValueError("an export needs at least one step")
        self._steps = tuple(steps)
        self._cancel = threading.Event()
        self._thread: threading.Thread | None = None
        self._state = "idle"
        self._progress = 0
        self._result: Any = None
        self._error: Exception | None = None

    @property
    def state(self) -> str:
        """``idle``, ``running``, ``done``, ``cancelled`` or ``failed``."""
        return self._state

    @property
    def progress(self) -> int:
        """How much of the export is behind us, in whole percent."""
        return self._progress

    @property
    def error(self) -> Exception | None:
        """What went wrong, when the state is ``failed``."""
        return self._error

    @property
    def result(self) -> Any:
        """What the last step returned, once the job is done."""
        return self._result

    def is_running(self) -> bool:
        """Whether the worker thread is still alive."""
        return self._thread is not None and self._thread.is_alive()

    def cancel(self) -> None:
        """Ask the job to stop at the next step boundary."""
        self._cancel.set()

    def start(self) -> ExportJob:
        """Begin the export on a worker thread and return at once."""
        if self._thread is not None:
            raise RuntimeError("this export has already been started")
        self._state = "running"
        self._thread = threading.Thread(target=self._run, name="omni-report-export", daemon=True)
        self._thread.start()
        return self

    def _run(self) -> None:
        """Run the steps in order, stopping between them when cancelled."""
        try:
            for index, (_name, work) in enumerate(self._steps, start=1):
                if self._cancel.is_set():
                    self._state = "cancelled"
                    return
                self._result = work()
                self._progress = int(100 * index / len(self._steps))
            self._state = "done"
        except BaseException as error:  # the caller gets it back from wait()
            self._error = error if isinstance(error, Exception) else Exception(str(error))
            self._state = "failed"

    def wait(self, timeout: float | None = None) -> Any:
        """Block until the export ends, then return its result or raise its reason."""
        if self._thread is None:
            raise RuntimeError("this export has not been started")
        self._thread.join(timeout)
        if self.is_running():
            raise TimeoutError(f"the export is still running after {timeout} seconds")
        if self._state == "cancelled":
            raise ExportCancelledError("the export was cancelled")
        if self._state == "failed" and self._error is not None:
            raise self._error
        return self._result


def export_in_background(*steps: Step) -> ExportJob:
    """Start an export on a worker thread and hand back the job running it."""
    return ExportJob(steps).start()


def write_report_in_background(report: Report, path: str | Path, *, lang: str = "ar") -> ExportJob:
    """Write one already-built report off the calling thread."""
    from omni.reporting.table_report import write_report  # noqa: PLC0415 - loaded when asked

    target = Path(path)

    def _write() -> Path:
        return write_report(report, target, lang=lang)

    return export_in_background(("writing", _write))
