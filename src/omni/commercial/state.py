r"""Where this installation keeps what it must remember between runs.

Everything the product stores about itself - the licence, the trial record, the
downloaded update and the version history - lives under one folder that belongs
to the user, not to the installation folder. That is what lets an upgrade replace
``C:\Program Files\OmniAnalyzer`` without touching a single licence or a single
project: the installer owns the program, this folder owns the facts.

The location follows the platform: ``%LOCALAPPDATA%\OmniAnalyzer`` on Windows,
``$XDG_STATE_HOME/OmniAnalyzer`` elsewhere, and ``~/.omnianalyzer`` when neither
is set. ``OMNI_STATE_DIR`` overrides all of it, which is what the tests use so a
test run never writes into the machine's real state.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Final

__all__ = [
    "APP_FOLDER",
    "STATE_ENV",
    "UpdatePaths",
    "ensure_dir",
    "licence_file",
    "state_root",
    "today_local",
    "trial_file",
]

#: The folder name inside the platform's state directory.
APP_FOLDER: Final = "OmniAnalyzer"

#: Set this to put every file the product owns somewhere else.
STATE_ENV: Final = "OMNI_STATE_DIR"


def state_root() -> Path:
    """The folder that holds this installation's licence, updates and history."""
    chosen = os.environ.get(STATE_ENV)
    if chosen:
        return Path(chosen)
    base = os.environ.get("LOCALAPPDATA") or os.environ.get("XDG_STATE_HOME")
    if base:
        return Path(base) / APP_FOLDER
    return Path.home() / ".omnianalyzer"


def today_local() -> date:
    """The machine's own calendar day.

    A licence runs out on a date a person can read, not on an instant in UTC, so
    the comparison uses the same day the user's calendar shows. This is the one
    place that reads the clock: everything else takes a date as an argument and
    stays a pure function of the file and the day.
    """
    return date.today()  # noqa: DTZ011 - a licence expires on a local calendar day


def ensure_dir(path: Path) -> Path:
    """Create a folder and its parents if they are not there, and hand it back."""
    path.mkdir(parents=True, exist_ok=True)
    return path


def licence_file(root: Path | None = None) -> Path:
    """The signed licence this installation reads, whether or not it exists yet."""
    return (root or state_root()) / "licence.json"


def trial_file(root: Path | None = None) -> Path:
    """The record of when the trial began, kept apart from a real licence."""
    return (root or state_root()) / "trial.json"


@dataclass(frozen=True)
class UpdatePaths:
    """The update folders and files under one state root."""

    root: Path

    @property
    def updates(self) -> Path:
        """The folder that holds everything about updates."""
        return self.root / "updates"

    @property
    def downloads(self) -> Path:
        """Where an archive is written while it downloads, and kept once verified."""
        return self.updates / "downloads"

    @property
    def backups(self) -> Path:
        """Where the previous version is kept so a failed update can go back."""
        return self.updates / "backups"

    @property
    def staging(self) -> Path:
        """Where an archive is unpacked before it replaces anything."""
        return self.updates / "staging"

    @property
    def pending(self) -> Path:
        """The note that says an update is unpacked and waits for a restart."""
        return self.updates / "pending.json"

    @property
    def history(self) -> Path:
        """The append-only log of every install, rollback and failure."""
        return self.updates / "history.jsonl"

    @property
    def installed(self) -> Path:
        """What is installed right now, and which version it replaced."""
        return self.updates / "installed.json"

    def ensure(self) -> UpdatePaths:
        """Create the folders an update needs before it starts."""
        for folder in (self.downloads, self.backups, self.staging):
            ensure_dir(folder)
        return self
