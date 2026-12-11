"""A file a person can send when the program dies, instead of only a log line.

The startup log records that something failed; it does not survive a hard crash
(a segfault, an aborted native call) because the interpreter never gets to write.
Two things fix that, and neither changes how the program starts:

``faulthandler`` writes the Python stack of every thread when the process dies
from a signal, and an unhandled exception writes one small text file beside the
startup log with the traceback, the versions and the machine.

The retention policy already knows this artifact: :class:`omni.security.retention`
has a ``crash_dump`` kind with its own number of days, so a dump is not kept
forever and is not a surprise in the folder.
"""

from __future__ import annotations

import faulthandler
import os
import platform
import sys
import time
import traceback
from pathlib import Path
from typing import Any, Final

__all__ = ["DUMP_PREFIX", "crash_dir", "install", "write_dump"]

#: The name every dump starts with, so the retention policy and a person can find them.
DUMP_PREFIX: Final = "crash-"

_installed: bool = False

#: The open handle ``faulthandler`` writes to. It has to outlive the call: if it
#: is collected, the handler is left writing into a closed file.
_handle: Any = None


def crash_dir() -> Path:
    """Where dumps go: beside the startup log, in the same per-user folder."""
    base = os.environ.get("LOCALAPPDATA") or os.environ.get("XDG_STATE_HOME")
    root = Path(base) if base else Path.home() / ".local" / "state"
    return root / "OmniAnalyzer"


def _target(directory: Path | None = None) -> Path:
    """The path for this dump, named so two dumps in one second cannot collide."""
    folder = Path(directory) if directory is not None else crash_dir()
    folder.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    return folder / f"{DUMP_PREFIX}{stamp}-{os.getpid()}.txt"


def write_dump(
    kind: type[BaseException] | str,
    error: BaseException | None = None,
    tb: Any = None,
    *,
    directory: Path | None = None,
) -> Path | None:
    """Write one crash file and return where it landed; never raise.

    The caller is an exception handler: a dump that fails must not replace the
    error it was called to describe, so every failure here returns ``None``.
    """
    try:
        target = _target(directory)
        name = kind if isinstance(kind, str) else kind.__name__
        lines = [
            f"time: {time.strftime('%Y-%m-%dT%H:%M:%S%z')}",
            f"kind: {name}",
            f"python: {platform.python_version()}",
            f"platform: {platform.platform()}",
            f"machine: {platform.machine()}",
            f"pid: {os.getpid()}",
            f"executable: {sys.executable}",
            "",
        ]
        if error is not None:
            lines.extend(traceback.format_exception(type(error), error, tb))
        target.write_text("\n".join(lines) + "\n", encoding="utf-8")
    except Exception:  # a dump must never replace the error it describes
        return None
    return target


def install(directory: Path | None = None) -> Path | None:
    """Turn on ``faulthandler`` for a hard crash; call it once at startup.

    Returns the file the fault handler writes to, or ``None`` when it could not
    be opened. Calling it twice does nothing the second time.
    """
    global _installed, _handle  # noqa: PLW0603 - one handler per process, by definition
    if _installed:
        return None
    try:
        folder = Path(directory) if directory is not None else crash_dir()
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / "faulthandler.log"
        handle = target.open("a", encoding="utf-8")
    except OSError:
        return None
    faulthandler.enable(file=handle, all_threads=True)
    _handle = handle
    _installed = True
    return target
