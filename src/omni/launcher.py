"""The first thing a built application runs: the window, or a parser child.

A frozen build is one executable, so ``sys.executable`` inside it is that
executable and it has no ``-m``. The parser child is therefore started with a
flag on the same executable, and this module answers that flag before
``omni.desktop`` is imported, so a child never pays for Qt or a window.

From source nothing changes: ``python -m omni.desktop`` still opens the window,
and the child is still ``python -m omni.readers.worker``.
"""

from __future__ import annotations

import io
import multiprocessing
import os
import sys

from omni.core.frozen import (  # the distributor the shipped build used
    PARSER_WORKER_FLAG,
    PARSER_WORKER_MODULE,
    PLUGIN_WORKER_FLAG,
    PLUGIN_WORKER_MODULE,
    WORKER_FAILED,
    WORKERS,
    parser_worker_argv,
    run_parser_worker,
    run_worker,
    worker_request,
)

__all__ = ["main", "serving_as_parser"]


def serving_as_parser(argv: list[str] | None = None) -> bool:
    """Whether these arguments ask this process to be a worker child."""
    tokens = sys.argv[1:] if argv is None else list(argv)
    return PARSER_WORKER_FLAG in tokens or PLUGIN_WORKER_FLAG in tokens


def _ensure_streams() -> None:
    """A windowed build can start with no standard streams; give the child real ones.

    The parent reads the child's standard output through a pipe, so the handles
    exist; Python only leaves ``sys.stdin``/``sys.stdout`` unset when it cannot
    see a console. A parser child answers on the pipe either way.
    """
    if sys.stdin is None:
        sys.stdin = io.TextIOWrapper(os.fdopen(0, "rb", closefd=False))
    if sys.stdout is None:
        sys.stdout = io.TextIOWrapper(os.fdopen(1, "wb", closefd=False))


def main(argv: list[str] | None = None) -> int:
    """Answer as a parser child when asked, otherwise open the window."""
    # A multiprocessing child re-runs this entry point, so the call that turns
    # that child into the job it was given comes first, before anything else.
    multiprocessing.freeze_support()
    tokens = list(sys.argv[1:] if argv is None else argv)
    request = worker_request(tokens)
    if request is not None:
        _ensure_streams()
        return run_worker(*request)
    from omni.desktop import main as desktop_main  # noqa: PLC0415 - Qt loads from here

    return int(desktop_main(tokens))


if __name__ == "__main__":
    raise SystemExit(main())
