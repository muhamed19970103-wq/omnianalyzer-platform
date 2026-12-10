"""Running OCR in separate processes, so a crash is a reported event.

Tesseract is a subprocess already, but the preprocessing and the parsing around
it are ours, and a native crash inside a codec or a recogniser would otherwise
kill the whole extraction. Every heavy task runs in a spawned process; the parent
waits with a timeout, kills what overruns, and records the exit code. A worker
that dies is a fact in the report, not a lost run.
"""

from __future__ import annotations

import contextlib
import multiprocessing as mp
import os
import signal
import subprocess
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from omni.core.exceptions import OmniError

WORKER_TIMEOUT_SECONDS = 180.0
POLL_SECONDS = 0.02

#: Named once, as a plain bool. A literal ``sys.platform == "win32"`` inside a
#: function lets a Windows type check call the POSIX branch unreachable, which
#: is true for that platform and useless as a gate.
_WINDOWS: bool = sys.platform == "win32"


class WorkerError(OmniError):
    """Raised when a worker cannot be started or returns garbage."""

    def __init__(
        self, message: str, *, code: str = "OMNI-EXT-040", context: dict[str, Any] | None = None
    ) -> None:
        """Build the error with a taxonomy code and a context mapping."""
        super().__init__(message, code=code, context=context or {})


@dataclass(frozen=True, slots=True)
class WorkerOutcome:
    """What happened when one task ran in its own process."""

    task: str
    ok: bool
    payload: dict[str, Any] = field(default_factory=dict)
    error: str = ""
    code: str = ""
    exit_code: int | None = None
    killed: bool = False
    seconds: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        """Serialise for the report."""
        return {
            "task": self.task,
            "ok": self.ok,
            "error": self.error,
            "code": self.code,
            "exit_code": self.exit_code,
            "killed": self.killed,
            "seconds": round(self.seconds, 3),
        }


def _start_method() -> str:
    """Fork where the platform allows it, spawn otherwise.

    Fork is chosen on Linux because it starts in milliseconds and the child
    inherits the already-imported modules; spawn would re-import the whole
    scientific stack per page. Both are real processes, so a SIGKILL in either
    one is contained.
    """
    return "fork" if "fork" in mp.get_all_start_methods() else "spawn"


TASKS: dict[str, Callable[[dict[str, Any]], dict[str, Any]]] = {}


def register(
    name: str,
) -> Callable[
    [Callable[[dict[str, Any]], dict[str, Any]]], Callable[[dict[str, Any]], dict[str, Any]]
]:
    """Register a task by name so a spawned process can find it."""

    def decorator(
        function: Callable[[dict[str, Any]], dict[str, Any]],
    ) -> Callable[[dict[str, Any]], dict[str, Any]]:
        TASKS[name] = function
        return function

    return decorator


def _worker_main(task: str, payload: dict[str, Any], connection: Any) -> None:
    """Entry point of the child process."""
    try:
        # Importing the OCR module registers its task in this child process; the
        # spawn start method gives the child a fresh interpreter with no registry.
        import omni.extract.ocr  # noqa: F401, PLC0415 - registration side effect

        function = TASKS.get(task)
        if function is None:
            connection.send({"ok": False, "error": f"unknown task {task}", "code": "OMNI-EXT-041"})
            return
        connection.send({"ok": True, "payload": function(payload)})
    except OmniError as exc:
        connection.send({"ok": False, "error": str(exc), "code": exc.code})
    except BaseException as exc:
        connection.send(
            {"ok": False, "error": f"{type(exc).__name__}: {exc}", "code": "OMNI-EXT-042"}
        )
    finally:
        connection.close()


def _kill_group(pid: int, *, grouped: bool = True) -> None:
    """Kill a worker and everything it started.

    POSIX puts the worker in its own process group and signals the whole group.
    Windows has no process group to signal, so the tree is killed by pid with
    ``taskkill /T``, which walks from the parent to its children. That matters
    for the same reason on both platforms: a killed worker used to leave its
    tesseract child running, and two orphans were measured eating 400 MB and a
    full core minutes after the parent had given up on the page.

    A Windows job object with ``KILL_ON_JOB_CLOSE`` is stricter than taskkill -
    it also catches a grandchild that has already lost its parent - and is the
    next step if this ever proves leaky. The test that guards this behaviour
    spawns a real child, hangs, and checks the child's heartbeat stops.

    ``grouped`` says whether this worker really leads its own process group. A
    platform with no ``os.setpgid`` leaves the worker in the caller's group, and
    signalling that group would kill the program that asked for the kill.
    """
    if _WINDOWS:
        with contextlib.suppress(OSError, subprocess.SubprocessError):
            subprocess.run(
                ["taskkill", "/T", "/F", "/PID", str(pid)],
                check=False,
                capture_output=True,
                timeout=30,
            )
        return
    if grouped:
        # AttributeError as well as OSError: a platform without the call raises
        # the first, and a guard that names only the second hides it.
        with contextlib.suppress(OSError, AttributeError):
            os.killpg(  # type: ignore[attr-defined, unused-ignore]
                os.getpgid(pid),  # type: ignore[attr-defined, unused-ignore]
                signal.SIGKILL,  # type: ignore[attr-defined, unused-ignore]
            )
            return
    with contextlib.suppress(OSError):
        os.kill(pid, signal.SIGKILL)  # type: ignore[attr-defined, unused-ignore]


def run_isolated(
    task: str, payload: dict[str, Any], *, timeout: float = WORKER_TIMEOUT_SECONDS
) -> WorkerOutcome:
    """Run one task in a spawned process and report how it ended."""
    started = time.perf_counter()
    context = mp.get_context(_start_method())
    parent, child = context.Pipe(duplex=False)
    process = context.Process(  # type: ignore[attr-defined]
        target=_worker_main, args=(task, payload, child), daemon=True
    )
    process.start()
    child.close()
    # Put the worker in its own process group so a timeout kills the recogniser
    # processes it started as well. Without this, a killed worker leaves its
    # tesseract child running: two orphans were measured eating 400 MB and a
    # full core minutes after the parent had already given up on the page.
    # A process group is a POSIX idea: Windows has no os.setpgid at all, and
    # `contextlib.suppress(OSError)` does not catch the AttributeError a missing
    # attribute raises, so every run_isolated call on Windows died on this line.
    # The lookup is guarded, the call is guarded, and Windows kills the tree by
    # pid in _kill_group instead.
    setpgid = getattr(os, "setpgid", None)
    grouped = False
    if setpgid is not None:
        with contextlib.suppress(OSError):
            setpgid(process.pid, process.pid)
            grouped = True
    message: dict[str, Any] | None = None
    deadline = started + timeout
    while True:
        if parent.poll(POLL_SECONDS):
            try:
                message = parent.recv()
            except EOFError:
                message = None
            break
        if not process.is_alive():
            if parent.poll(0):
                try:
                    message = parent.recv()
                except EOFError:
                    message = None
            break
        if time.perf_counter() > deadline:
            _kill_group(process.pid, grouped=grouped)
            process.join(5)
            parent.close()
            return WorkerOutcome(
                task=task,
                ok=False,
                error=f"the worker did not finish within {timeout} seconds",
                code="OMNI-EXT-043",
                exit_code=process.exitcode,
                killed=True,
                seconds=time.perf_counter() - started,
            )
    process.join(5)
    exit_code = process.exitcode
    parent.close()
    elapsed = time.perf_counter() - started
    if message is None:
        return WorkerOutcome(
            task=task,
            ok=False,
            error=f"the worker died without a message (exit code {exit_code})",
            code="OMNI-EXT-044",
            exit_code=exit_code,
            seconds=elapsed,
        )
    if not message.get("ok"):
        return WorkerOutcome(
            task=task,
            ok=False,
            error=str(message.get("error", "")),
            code=str(message.get("code", "OMNI-EXT-042")),
            exit_code=exit_code,
            seconds=elapsed,
        )
    return WorkerOutcome(
        task=task,
        ok=True,
        payload=dict(message.get("payload") or {}),
        exit_code=exit_code,
        seconds=elapsed,
    )


@dataclass(slots=True)
class WorkerPool:
    """A one-at-a-time pool: the build box has one core, and honesty beats threads."""

    timeout: float = WORKER_TIMEOUT_SECONDS
    outcomes: list[WorkerOutcome] = field(default_factory=list)

    def run(self, task: str, payload: dict[str, Any]) -> WorkerOutcome:
        """Run one task in isolation and remember the outcome."""
        outcome = run_isolated(task, payload, timeout=self.timeout)
        self.outcomes.append(outcome)
        return outcome

    @property
    def crashes(self) -> int:
        """How many workers died or were killed."""
        return sum(1 for outcome in self.outcomes if not outcome.ok)

    def summary(self) -> dict[str, Any]:
        """Counts for the report."""
        return {
            "tasks": len(self.outcomes),
            "failures": self.crashes,
            "killed": sum(1 for outcome in self.outcomes if outcome.killed),
            "seconds": round(sum(outcome.seconds for outcome in self.outcomes), 3),
        }


@register("crash_on_purpose")
def _crash_on_purpose(payload: dict[str, Any]) -> dict[str, Any]:
    """Deliberately kill this worker with SIGKILL, to prove isolation."""
    # SIGKILL does not exist on Windows, so the default is looked up by name and
    # falls back to SIGTERM there; the task still ends the process either way.
    default = getattr(signal, "SIGKILL", signal.SIGTERM)
    signal_number = int(payload.get("signal", default))
    os.kill(os.getpid(), signal_number)
    return {"unreachable": True}


@register("echo")
def _echo(payload: dict[str, Any]) -> dict[str, Any]:
    """Return the payload; used to prove the pool survives a crash."""
    return {"echo": payload.get("value"), "pid": os.getpid()}


@register("spawn_child_then_hang")
def _spawn_child_then_hang(payload: dict[str, Any]) -> dict[str, Any]:
    """Start a long-lived child, say where it is, then hang.

    The timeout path has to kill a tree, not one process, so the test needs a
    real child to look for afterwards. The child writes a heartbeat file; if the
    heartbeat stops, the child is gone.
    """
    script = str(payload["script"])
    marker = Path(str(payload["marker"]))
    beat = Path(str(payload["beat"]))
    child = subprocess.Popen([sys.executable, script, str(beat)])
    # Wait for the child to prove it is running before the worker hangs, so the
    # test never races a slow spawn: by the time the timeout can fire, there is
    # a child to look for.
    waited = time.perf_counter() + 15.0
    while not beat.exists() and time.perf_counter() < waited:
        time.sleep(0.05)
    marker.write_text(str(child.pid), encoding="utf-8")
    while True:
        time.sleep(0.1)


@register("sleep_forever")
def _sleep_forever(payload: dict[str, Any]) -> dict[str, Any]:
    """Never return, so the timeout path can be tested on a real process."""
    _ = payload
    while True:
        time.sleep(0.1)
