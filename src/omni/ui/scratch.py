"""One scratch folder per process for every file the UI draws or exports.

A fresh ``mkdtemp`` wherever a picture was needed leaked a directory each time it
was needed. Measured on this box: 200 create-and-close cycles of one screen left
200 empty folders in ``/tmp``, and a full suite run reached 65,211 entries there
until the next call failed with "Too many links" (recorded in
``designer._preview_folder``). The folder is made once per kind and reused; the
files inside get a number from `scratch_number`, so two screens that draw at the
same time never write over each other's picture.

A folder made with ``keep=True`` is not deleted when the process exits: it holds
a file the reader was handed a path to, and a path that stops working the moment
the window closes is worse than a file left in ``/tmp``. That folder has a stable
name, because a random one per run would leave one folder behind per run, and it
is pruned: see `prune_exports`.
"""

from __future__ import annotations

import atexit
import itertools
import shutil
import tempfile
import time
from pathlib import Path

#: The folder made for each kind, so the second caller gets the same one.
_FOLDERS: dict[str, Path] = {}

#: Numbers handed out for file names inside those folders.
_NUMBERS = itertools.count(1)

#: How long an exported file stays. A week is long enough to go back and find it,
#: and short enough that a year of sessions cannot fill the folder.
EXPORT_KEEP_DAYS = 7


def scratch_folder(kind: str, *, keep: bool = False) -> Path:
    """The process's folder for ``kind``, made on first use and reused after.

    ``keep`` is read only when the folder is made: a folder that holds a file the
    reader keeps is left alone when the process exits.
    """
    folder = _FOLDERS.get(kind)
    if folder is not None and folder.is_dir():
        return folder
    if keep:
        # A kept folder is the one the reader is handed paths to, so it has the
        # same name in every run: a random one would leave a folder behind per
        # run, which is the leak this module exists to stop.
        folder = Path(tempfile.gettempdir()) / f"omni-{kind}"
        folder.mkdir(parents=True, exist_ok=True)
    else:
        folder = Path(tempfile.mkdtemp(prefix=f"omni-{kind}-"))
        atexit.register(shutil.rmtree, folder, True)
    _FOLDERS[kind] = folder
    return folder


def scratch_number() -> int:
    """A number no other caller in this process gets, for a file name."""
    return next(_NUMBERS)


def prune_exports(max_age_days: int = EXPORT_KEEP_DAYS, *, now: float | None = None) -> int:
    """Delete exported files older than ``max_age_days``, and nothing else.

    The export folder is the one folder that survives the process, so it is the
    one that would grow without a limit. Nothing newer than the cutoff is read or
    touched, and no other folder is opened.
    """
    folder = Path(tempfile.gettempdir()) / "omni-export"
    if not folder.is_dir():
        return 0
    cutoff = (time.time() if now is None else now) - max_age_days * 86_400
    removed = 0
    for path in folder.iterdir():
        try:
            if path.is_file() and path.stat().st_mtime < cutoff:
                path.unlink()
                removed += 1
        except OSError:  # a file another process is holding is not a startup failure
            continue
    return removed
