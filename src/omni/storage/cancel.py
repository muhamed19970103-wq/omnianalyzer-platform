"""Cooperative cancellation that also stops the work already running.

``omni.ui.jobs`` already carries a ``should_cancel`` callable, and a loop that
checks it stops at its next iteration. That is not enough for one long call: a
sort over ten million rows, a workbook export, a Parquet copy - each is a single
call into a library that does not look at our flag, so the window stays frozen
until it finishes.

A token here does both jobs:

* :meth:`CancellationToken.checkpoint` is what a loop calls between batches, so
  a chunked import or export stops inside a batch, not after the last one;
* :meth:`CancellationToken.attach` registers an interrupt for the call that is
  running (DuckDB's ``connection.interrupt()``), which stops a query in the
  middle instead of waiting for it.

Cancelling never leaves a half-written result presented as complete: the caller
gets :class:`CancelledError` and removes what it was writing.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any, Final

from omni.core.exceptions import OmniError

#: The taxonomy code the interface already shows for a cancelled job.
CANCELLED_CODE: Final[str] = "OMNI-JOB-004"


class CancelledError(OmniError):
    """Raised when a token has been cancelled."""

    def __init__(self, message: str = "the operation was cancelled") -> None:
        """Build the error the job layer already knows how to report."""
        super().__init__(message, code=CANCELLED_CODE)


class CancellationToken:
    """One cancellation flag, its interrupt, and the moment it was set."""

    __slots__ = ("_cancelled_at", "_event", "_interrupts", "_lock", "reason")

    def __init__(self) -> None:
        """Start uncancelled, with nothing attached."""
        self._event = threading.Event()
        self._interrupts: list[Callable[[], Any]] = []
        self._lock = threading.Lock()
        self._cancelled_at: float | None = None
        self.reason = ""

    # ---- state --------------------------------------------------------
    @property
    def cancelled(self) -> bool:
        """Whether cancellation was requested."""
        return self._event.is_set()

    @property
    def cancelled_at(self) -> float | None:
        """When cancellation was requested, for the latency a test asserts on."""
        return self._cancelled_at

    def cancel(self, reason: str = "") -> None:
        """Request cancellation and interrupt whatever is attached.

        Idempotent, and safe to call from the interface thread: the interrupts
        are the library's own (DuckDB's ``interrupt`` is thread-safe), so this
        returns immediately and the worker raises at its next checkpoint.
        """
        with self._lock:
            if self._event.is_set():
                return
            self.reason = reason
            self._cancelled_at = time.perf_counter()
            self._event.set()
            interrupts = list(self._interrupts)
        for interrupt in interrupts:
            try:
                interrupt()
            except Exception:
                continue

    def raise_if_cancelled(self) -> None:
        """Raise :class:`CancelledError` when cancellation was requested."""
        if self._event.is_set():
            raise CancelledError(self.reason or "the operation was cancelled")

    #: The name a loop reads better with.
    checkpoint = raise_if_cancelled

    def reset(self) -> None:
        """Clear the flag so the token can be reused for the next run."""
        with self._lock:
            self._event.clear()
            self._cancelled_at = None
            self.reason = ""

    # ---- interrupts ---------------------------------------------------
    def attach(self, interrupt: Callable[[], Any]) -> Callable[[], None]:
        """Register an interrupt for the running call; returns the remover."""
        with self._lock:
            self._interrupts.append(interrupt)
        if self._event.is_set():  # cancelled before it attached: stop now
            interrupt()

        def remove() -> None:
            with self._lock:
                if interrupt in self._interrupts:
                    self._interrupts.remove(interrupt)

        return remove

    @contextmanager
    def watching(self, interrupt: Callable[[], Any]) -> Iterator[CancellationToken]:
        """Attach an interrupt for the duration of a ``with`` block."""
        remove = self.attach(interrupt)
        try:
            yield self
        finally:
            remove()

    def watch_connection(self, connection: Any) -> Callable[[], None]:
        """Interrupt a DuckDB connection when this token is cancelled."""
        return self.attach(getattr(connection, "interrupt", lambda: None))

    # ---- loops --------------------------------------------------------
    def guard(self, items: Any, *, every: int = 1) -> Iterator[Any]:
        """Yield from an iterator, raising when cancellation is requested."""
        for index, item in enumerate(items):
            if every <= 1 or index % every == 0:
                self.raise_if_cancelled()
            yield item

    def sleep(self, seconds: float) -> None:
        """Wait, but return early when cancellation is requested."""
        self._event.wait(seconds)
        self.raise_if_cancelled()

    # ---- adapters -----------------------------------------------------
    @classmethod
    def from_should_cancel(cls, should_cancel: Callable[[], bool]) -> CancellationToken:
        """Bridge the job layer's ``should_cancel`` into a token.

        ``omni.ui.jobs`` hands work a plain callable; the long call needs a
        token, so the callable is polled by a small thread and turned into one.
        The thread is a daemon and stops with the process.
        """
        token = cls()

        def poll() -> None:
            while not token.cancelled:
                if should_cancel():
                    token.cancel()
                    return
                time.sleep(0.02)

        threading.Thread(target=poll, name="omni-cancel-bridge", daemon=True).start()
        return token

    def latency_seconds(self) -> float | None:
        """Seconds since cancellation was requested, for a test to assert on."""
        return None if self._cancelled_at is None else time.perf_counter() - self._cancelled_at


def cancel_after(token: CancellationToken, seconds: float) -> threading.Timer:
    """Cancel a token after ``seconds``; returns the timer so a test can stop it."""
    timer = threading.Timer(seconds, token.cancel)
    timer.daemon = True
    timer.start()
    return timer
