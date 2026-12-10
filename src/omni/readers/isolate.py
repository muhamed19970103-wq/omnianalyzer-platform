"""Run a risky parser in a child process, so a hostile file stops there.

The product promises that a corrupt or deliberately hostile file cannot end the
application. A thread cannot deliver that promise: a native crash inside a codec,
a part that exhausts memory, or a loop that never ends all take the whole process
down with them. So each risky reader runs in a process of its own, and the parent
receives either the result or one short failure.

Two mechanisms, one contract:

* on POSIX, ``os.fork``: the child inherits the parent's imports, so a reader
  starts without paying for an interpreter;
* elsewhere, a fresh interpreter runs :mod:`omni.readers.worker` with the request
  on its standard input, because Windows has no fork.

Either way the parent holds a wall-clock deadline, kills the child when it passes,
and turns a child that died (a signal, the out-of-memory killer) into an error it
can report, rather than a crash the user sees.
"""

from __future__ import annotations

import contextlib
import os
import pickle
import select
import signal
import subprocess
import sys
import time
import warnings
from typing import Any, Final

from omni.core.exceptions import OmniError
from omni.core.frozen import PARSER_WORKER_FLAG, worker_command

#: How long one reader may take before the parent kills it. A 50,000-row workbook
#: preview takes seconds; five minutes is the point where waiting stops being
#: useful and a hung parser becomes a bug report.
DEFAULT_TIMEOUT_SECONDS: Final[float] = 300.0

#: The module that runs a reader in a fresh interpreter on platforms without fork.
WORKER_MODULE: Final[str] = "omni.readers.worker"


def command() -> list[str]:
    """The command that starts a parser child, built for the way we are running.

    From source the child is ``python -m omni.readers.worker``. In a built
    application it is the application itself with a flag, because there is no
    interpreter to name and no module switch to pass. The rule lives in
    :mod:`omni.core.frozen`; this is the reader's use of it.
    """
    return worker_command(PARSER_WORKER_FLAG, WORKER_MODULE)


#: Every reader that may be isolated, and the function that does the work. The
#: targets are the inline functions on purpose: calling the public wrapper inside
#: the child would ask for another child, forever.
TASKS: Final[dict[str, tuple[str, str]]] = {
    "preview": ("omni.imports.service", "_preview_inline"),
    "read_docx": ("omni.readers.ooxml", "_read_docx_inline"),
    "read_eml": ("omni.readers.mail", "_read_eml_inline"),
}

_CHILD = False


class IsolationError(RuntimeError):
    """Raised when a parser child hung, died, or could not report its result."""


def in_child() -> bool:
    """Whether this process already is the isolated side of the boundary."""
    return _CHILD


def mark_child() -> None:
    """Mark this process as the child, so a nested reader runs here and not deeper."""
    global _CHILD  # noqa: PLW0603 - one flag, set once, in the child only
    _CHILD = True


#: One registered reader: the module that holds it and the function to call.
Target = tuple[str, str]


def call(task: str | Target, args: tuple[Any, ...]) -> Any:
    """Run one registered reader in this process, without a new boundary.

    A task name is resolved through :data:`TASKS`, and a ``(module, attribute)``
    pair is used as it stands. The pair is what crosses to a spawned child: a
    fresh interpreter has an empty registry, so asking it to look a name up by
    hand only works for tasks the package registers on import. A reader that the
    caller registered itself worked on POSIX, where the child inherits the
    registry through ``fork``, and failed on Windows with a ``KeyError`` for a
    task the parent had just run. The parent resolves the name; the child runs
    what it was given.
    """
    target: Target = TASKS[task] if isinstance(task, str) else (str(task[0]), str(task[1]))
    module_name, attribute = target
    module = __import__(module_name, fromlist=[attribute])
    return getattr(module, attribute)(*args)


def run(task: str, args: tuple[Any, ...], *, timeout: float = DEFAULT_TIMEOUT_SECONDS) -> Any:
    """Run one registered reader behind a process boundary and return its result."""
    if _CHILD:
        return call(task, args)
    _prewarm(task)
    if hasattr(os, "fork"):
        return _forked(task, args, timeout)
    return _spawned(task, args, timeout)


def outcome_bytes(task: str | Target, args: tuple[Any, ...]) -> bytes:
    """Run a reader and pickle its outcome, for the child side of the boundary."""
    error: BaseException | None = None
    try:
        outcome: tuple[str, Any] = ("ok", call(task, args))
    except BaseException as failure:  # the parent decides what it means
        error = failure
        outcome = ("error", _encode(failure))
    try:
        return pickle.dumps(outcome, protocol=pickle.HIGHEST_PROTOCOL)
    except Exception:  # an unpicklable result is still a result
        described = "the parser failed with an error it could not describe"
        if error is not None:
            with contextlib.suppress(Exception):  # even str() can fail on a broken object
                described = f"{type(error).__name__}: {error}"
        return pickle.dumps(("unpicklable", described), protocol=pickle.HIGHEST_PROTOCOL)


def _prewarm(task: str) -> None:
    """Import the reader this task needs before forking, and nothing else.

    A child forked while another thread holds an import lock can wait on that
    lock forever, because the thread that holds it does not exist in the child.
    Importing here means the child finds the module already in memory. Only the
    module for this task: importing the workbook pipeline to read a mail cost the
    child a hundred megabytes it never used.
    """
    module_name, _attribute = TASKS[task]
    with contextlib.suppress(Exception):  # the reader's own call reports the failure
        __import__(module_name)


def _forked(task: str, args: tuple[Any, ...], timeout: float) -> Any:
    read_fd, write_fd = os.pipe()
    with warnings.catch_warnings():
        # Python 3.12 warns about fork in a multi-threaded process. The child does
        # no work that needs another thread: it reads a file and writes one pickle.
        warnings.simplefilter("ignore", DeprecationWarning)
        pid = os.fork()
    if pid == 0:
        os.close(read_fd)
        code = 70
        try:
            mark_child()
            payload = outcome_bytes(task, args)
            with os.fdopen(write_fd, "wb") as stream:
                stream.write(payload)
            code = 0
        finally:
            os._exit(code)
    os.close(write_fd)
    try:
        data = _read_until(read_fd, time.monotonic() + timeout)
    except TimeoutError:
        _kill(pid)
        raise IsolationError(
            f"the parser did not finish within {timeout:.0f} seconds and was stopped"
        ) from None
    finally:
        os.close(read_fd)
    _reap(pid)
    return _restore(data)


def _spawned(task: str, args: tuple[Any, ...], timeout: float) -> Any:
    # The resolved target, not the name: this child is a fresh interpreter with
    # an empty registry, and only the parent knows where the task lives.
    payload = pickle.dumps((TASKS[task], args), protocol=pickle.HIGHEST_PROTOCOL)
    try:
        completed = subprocess.run(  # noqa: S603 - a fixed interpreter and module, no shell
            command(),
            input=payload,
            capture_output=True,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired:
        raise IsolationError(
            f"the parser did not finish within {timeout:.0f} seconds and was stopped"
        ) from None
    if not completed.stdout:
        detail = completed.stderr.decode("utf-8", "replace").strip().splitlines()
        tail = f": {detail[-1]}" if detail else ""
        raise IsolationError(f"the parser process ended with code {completed.returncode}{tail}")
    return _restore(completed.stdout)


def _read_until(fd: int, deadline: float) -> bytes:
    chunks: list[bytes] = []
    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError
        ready, _, _ = select.select([fd], [], [], remaining)
        if not ready:
            raise TimeoutError
        chunk = os.read(fd, 1 << 16)
        if not chunk:
            return b"".join(chunks)
        chunks.append(chunk)


def _kill(pid: int) -> None:
    with contextlib.suppress(ProcessLookupError):
        os.kill(pid, signal.SIGKILL)
    _reap(pid)


def _reap(pid: int) -> None:
    with contextlib.suppress(ChildProcessError):
        os.waitpid(pid, 0)


def _restore(data: bytes) -> Any:
    if not data:
        raise IsolationError("the parser process died without reporting a result")
    try:
        outcome = pickle.loads(data)  # noqa: S301 - written by our own child
    except Exception:  # a truncated report is a failure, not a result
        raise IsolationError(
            "the parser process reported a result this process could not read"
        ) from None
    kind = outcome[0]
    if kind == "ok":
        return outcome[1]
    if kind == "unpicklable":
        raise IsolationError(f"the parser failed: {outcome[1]}")
    error = _decode(outcome[1])
    raise error


def _encode(error: BaseException) -> dict[str, Any]:
    if isinstance(error, OmniError):
        return {
            "kind": "omni",
            "module": type(error).__module__,
            "class": type(error).__name__,
            "message": error.message,
            "code": error.code,
            "context": dict(error.context),
        }
    return {
        "kind": "other",
        "module": type(error).__module__,
        "class": type(error).__name__,
        "message": str(error),
    }


def _decode(record: dict[str, Any]) -> BaseException:
    rebuilt = _rebuild(record)
    if rebuilt is not None:
        return rebuilt
    return IsolationError(f"the parser failed: {record.get('class')}: {record.get('message')}")


def _rebuild(record: dict[str, Any]) -> BaseException | None:
    """Rebuild the reader's own error type, so callers catch what they expect.

    A plugin's own failure is part of the contract: a caller that asks a plugin
    for a preview and catches ``PluginFailure`` must still catch it after the
    plugin ran in a child. An OmniError keeps its code and context; any other
    exception is rebuilt from its message, and an unknown type becomes a plain
    isolation error rather than a lie about what happened.
    """
    try:
        module = __import__(str(record["module"]), fromlist=[str(record["class"])])
        error_type = getattr(module, str(record["class"]))
    except Exception:  # an unknown type becomes a plain isolation error
        return None
    message = str(record.get("message", ""))
    if record.get("kind") == "omni":
        built = None
        try:
            built = error_type(
                message,
                code=str(record["code"]),
                context=dict(record.get("context") or {}),
            )
        except Exception:  # a type with a different signature falls through
            built = None
        if isinstance(built, OmniError):
            return built
    try:
        plain = error_type(message)
    except Exception:  # a type that needs more than a message cannot be rebuilt
        return None
    return plain if isinstance(plain, BaseException) else None
