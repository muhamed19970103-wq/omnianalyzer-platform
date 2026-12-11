"""How a worker child is started, from source and from a built application.

A frozen build is one executable. Inside it ``sys.executable`` is that
executable, and it has no ``-m``: asking it to run ``-m some.module`` ends in
"unrecognized arguments" before a line of the program runs. Every child the app
starts therefore goes through :func:`worker_command`, and nowhere else writes
``-m`` by hand.

``multiprocessing`` children are a different problem: a spawned child re-runs the
entry point, so the entry point calls :func:`multiprocessing.freeze_support`
before it does anything else.
"""

from __future__ import annotations

import sys
from pathlib import Path

__all__ = [
    "PARSER_WORKER_FLAG",
    "PARSER_WORKER_MODULE",
    "PLUGIN_WORKER_FLAG",
    "PLUGIN_WORKER_MODULE",
    "WORKERS",
    "WORKER_FAILED",
    "frozen",
    "parser_worker_argv",
    "resource_root",
    "run_parser_worker",
    "run_worker",
    "worker_command",
    "worker_request",
]

#: The flag that makes the built application act as a file-reader child.
PARSER_WORKER_FLAG = "--omni-parser-worker"
#: The flag that makes the built application act as a plugin child.
PLUGIN_WORKER_FLAG = "--omni-plugin-worker"
PARSER_WORKER_MODULE = "omni.readers.worker"
PLUGIN_WORKER_MODULE = "omni.plugins.worker"
WORKER_FAILED = 1

#: Every child this program can be asked to be, by flag: the parser isolates a
#: hostile file, the plugin sandbox isolates someone else's code.
WORKERS: dict[str, str] = {
    PARSER_WORKER_FLAG: PARSER_WORKER_MODULE,
    PLUGIN_WORKER_FLAG: PLUGIN_WORKER_MODULE,
}


def frozen() -> bool:
    """Whether this process is a built application rather than a source run."""
    return bool(getattr(sys, "frozen", False))


def resource_root() -> Path:
    """The folder the program's own data files live in, source run or built application.

    From source it is the repository root, and the answer is the first folder on
    the way up that carries ``config``: ``src/omni/core/frozen.py`` is four deep.

    In a one-folder build PyInstaller puts the bundled files under ``_internal``,
    which is ``sys._MEIPASS``. Counting parents from ``__file__`` there lands
    beside the executable, not on the files: the tax packs, the sign-off folder
    and the expert config all read as missing, and the screens say «الملف مش
    موجود» about files that are shipped. The bundle is asked first for that
    reason.
    """
    bundle = getattr(sys, "_MEIPASS", None)
    here = Path(__file__).resolve()
    candidates = ([Path(str(bundle))] if bundle else []) + list(here.parents)
    for candidate in candidates:
        if (candidate / "config").is_dir():
            return candidate
    return here.parents[3]


def worker_command(flag: str, module: str) -> list[str]:
    """The command that starts a worker child, built for the way we are running.

    Frozen: the application itself with the flag that names the role.
    Source: the interpreter, ``-m``, and the module.
    """
    if frozen():
        return [sys.executable, flag]
    return [sys.executable, "-m", module]


def worker_request(arguments: list[str]) -> tuple[str, list[str]] | None:
    """Which worker this process was asked to be, and with what arguments.

    Two forms, on purpose: the explicit flag, and ``-m <module>`` as the older
    spawners wrote it. Builds before the flags existed started the child with
    ``-m``; keep reading that form so an older spawner still works against a
    newer build.
    """
    for flag, module in WORKERS.items():
        if arguments and arguments[0] == flag:
            return module, arguments[1:]
        if arguments[:1] == ["-m"] and arguments[1:2] == [module]:
            return module, arguments[2:]
    return None


def parser_worker_argv(arguments: list[str]) -> list[str] | None:
    """Return the parser worker's own arguments, or ``None`` for an ordinary start."""
    request = worker_request(arguments)
    if request is None or request[0] != PARSER_WORKER_MODULE:
        return None
    return request[1]


def run_worker(module_name: str, arguments: list[str]) -> int:
    """Run one worker in this process and return its exit code."""
    # Imported here, not at the top: this function is the one piece that runs
    # before the window's imports, and it has to stand on its own.
    import importlib  # noqa: PLC0415
    import inspect  # noqa: PLC0415
    import runpy  # noqa: PLC0415

    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    try:
        module = importlib.import_module(module_name)
    except ImportError as error:
        sys.stderr.write(f"omni-desktop: worker is missing from this build: {error}\n")
        return WORKER_FAILED
    sys.argv = [module_name, *arguments]
    entry = getattr(module, "main", None) or getattr(module, "run", None)
    if entry is None:
        runpy.run_module(module_name, run_name="__main__")
        return 0
    takes_arguments = bool(inspect.signature(entry).parameters)
    try:
        result = entry(arguments) if takes_arguments else entry()
    except Exception:
        import traceback  # noqa: PLC0415 - only the failure path needs it

        traceback.print_exc()
        return WORKER_FAILED
    return int(result or 0)


def run_parser_worker(arguments: list[str]) -> int:
    """Run the parser worker in this process and return its exit code."""
    return run_worker(PARSER_WORKER_MODULE, arguments)
