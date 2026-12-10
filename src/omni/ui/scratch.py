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
the window closes is worse than a file left in ``/tmp``.
"""

from __future__ import annotations

import atexit
import itertools
import shutil
import tempfile
from pathlib import Path

#: The folder made for each kind, so the second caller gets the same one.
_FOLDERS: dict[str, Path] = {}

#: Numbers handed out for file names inside those folders.
_NUMBERS = itertools.count(1)


def scratch_folder(kind: str, *, keep: bool = False) -> Path:
    """The process's folder for ``kind``, made on first use and reused after.

    ``keep`` is read only when the folder is made: a folder that holds a file the
    reader keeps is left alone when the process exits.
    """
    folder = _FOLDERS.get(kind)
    if folder is not None and folder.is_dir():
        return folder
    folder = Path(tempfile.mkdtemp(prefix=f"omni-{kind}-"))
    _FOLDERS[kind] = folder
    if not keep:
        atexit.register(shutil.rmtree, folder, True)
    return folder


def scratch_number() -> int:
    """A number no other caller in this process gets, for a file name."""
    return next(_NUMBERS)
