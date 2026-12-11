"""Deleting a project and every copy the program made of it.

"Delete the project" is easy to say and easy to get half right: the folder goes
and the exports, the logs, the crash dumps and the recent-projects entry stay
behind, which is exactly the copy nobody remembers. This module deletes what it
can name, says what it would not touch and why, and refuses outright when a path
looks like something larger than a project -- a home directory or a filesystem
root is a mistake, not a target.

It does not import the storage layer, on purpose: ``omni.security`` sits below it,
and a delete that needs the project format loaded cannot delete a project whose
format is broken, which is when someone most wants it gone.
"""

from __future__ import annotations

import json
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Final

from omni.core.exceptions import OmniError

__all__ = ["PurgeRefusedError", "PurgeReport", "PurgeRequest", "purge"]

#: A path shallower than this is never a project: ``/`` and ``/tmp`` are mistakes.
MIN_PARTS: Final[int] = 2

#: A project root is recognised by this file, the one the project format writes first.
MANIFEST_NAME: Final[str] = "manifest.json"

#: Directories a purge must never target, however the caller built the path.
SYSTEM_DIRS: Final[frozenset[str]] = frozenset(
    {
        "/",
        "/tmp",  # noqa: S108 - a denylist entry, not a temporary path
        "/var",
        "/etc",
        "/usr",
        "/opt",
        "/home",
        "/root",
        "/Users",
        "/System",
        "/Library",
        "/Applications",
        "C:\\",
        "C:\\Windows",
        "C:\\Users",
        "C:\\Program Files",
    }
)

#: Names of the copies a project leaves inside its own directory.
IN_PROJECT_COPIES: Final[tuple[str, ...]] = (
    "objects",
    "tmp",
    "keys",
    "catalog.db",
    "journal.jsonl",
    "manifest.json",
)


class PurgeRefusedError(OmniError):
    """Raised when a purge is asked for something that is not a project."""

    def __init__(self, path: Path, reason: str) -> None:
        """Name the path and the reason, so the refusal can be read."""
        super().__init__(
            f"مش هحذف «{path}»: {reason}.",
            code="OMNI-SEC-030",
            context={"path": str(path), "reason": reason},
        )
        self.path = path
        self.reason = reason


@dataclass(frozen=True, slots=True)
class PurgeRequest:
    """What to delete: the project, the copies outside it, and the recent list."""

    project_root: Path
    extra_paths: tuple[Path, ...] = ()
    recent_projects_file: Path | None = None
    #: Delete a directory that has no manifest: for a project too broken to open.
    force: bool = False


@dataclass(frozen=True, slots=True)
class PurgeReport:
    """What was removed, what was kept and why, and what was not there."""

    removed: tuple[str, ...] = ()
    kept: tuple[tuple[str, str], ...] = field(default=())
    missing: tuple[str, ...] = ()
    recent_entries_removed: int = 0

    @property
    def complete(self) -> bool:
        """True when nothing was left behind for a reason other than absence."""
        return not self.kept

    def to_dict(self) -> dict[str, Any]:
        """The report as JSON, for a screen or a log line."""
        return {
            "removed": list(self.removed),
            "kept": [{"path": path, "reason": reason} for path, reason in self.kept],
            "missing": list(self.missing),
            "recent_entries_removed": self.recent_entries_removed,
            "complete": self.complete,
        }


def purge(request: PurgeRequest) -> PurgeReport:
    """Delete the project, its known copies, and its entry in the recent list."""
    root = _resolve(request.project_root)
    _guard(root)
    if not root.exists():
        raise PurgeRefusedError(root, "المشروع غير موجود، فمفيش حاجة أتأكد من حذفها")
    if not request.force and not (root / MANIFEST_NAME).exists():
        raise PurgeRefusedError(
            root,
            "المجلد مفيهوش manifest.json، يعني مش مشروع معروف؛ لو متأكد استخدم force",
        )

    removed: list[str] = []
    kept: list[tuple[str, str]] = []
    missing: list[str] = []

    for path in (root, *(_resolve(item) for item in request.extra_paths)):
        _guard(path)
        if path.is_symlink():
            kept.append((str(path), "رابط رمزي: مش هتتبعه، عشان ما أمسحش حاجة بره المشروع"))
            continue
        if not path.exists():
            missing.append(str(path))
            continue
        if path.is_dir():
            shutil.rmtree(path)
        else:
            path.unlink()
        removed.append(str(path))

    scrubbed = 0
    if request.recent_projects_file is not None:
        scrubbed = _scrub_recent(request.recent_projects_file, root)

    return PurgeReport(
        removed=tuple(removed),
        kept=tuple(kept),
        missing=tuple(missing),
        recent_entries_removed=scrubbed,
    )


def _resolve(path: Path) -> Path:
    """The absolute form, without following the last link (symlinks are reported)."""
    return Path(path).expanduser().absolute()


def _fold_path(text: str) -> str:
    r"""A path folded the way Windows compares it, on any platform.

    Windows treats ``C:\\Windows``, ``c:/windows`` and ``C:\\WINDOWS`` as one folder.
    ``os.path.normcase`` only folds when the program runs on Windows, so a guard
    built on it passes its Linux tests and misses on the machine it protects.
    """
    return text.replace("/", "\\").rstrip("\\").casefold()


#: ``SYSTEM_DIRS`` folded once, so every purge does not rebuild the set.
_SYSTEM_DIRS_FOLDED: Final[frozenset[str]] = frozenset(_fold_path(entry) for entry in SYSTEM_DIRS)


#: System folders whose own children can still be a project: the user's tree.
#: ``C:\\Users\\someone\\projects`` is a project; ``C:\\Users`` is not.
_USER_CONTAINERS: Final[frozenset[str]] = frozenset(
    {_fold_path(entry) for entry in ("/home", "/root", "/tmp", "/Users", "C:\\Users")}  # noqa: S108 - denylist entries
)


def _is_system_dir(path: Path) -> bool:
    r"""True when the path names a system folder, however it was written.

    A system folder and anything below it is refused, except below the folders
    that hold people's own work: ``C:\\Windows\\System32`` is not a project and
    ``C:\\Users\\someone\\projects`` is.
    """
    folded = _fold_path(str(path))
    if folded in _SYSTEM_DIRS_FOLDED:
        return True
    for entry in _SYSTEM_DIRS_FOLDED:
        if (
            entry
            and not entry.endswith(":")  # a drive root is not a subtree to refuse
            and entry not in _USER_CONTAINERS
            and folded.startswith(entry + "\\")
        ):
            return True
    return path == Path(path.anchor)


def _guard(path: Path) -> None:
    """Refuse a target that is bigger than a project, or is the home directory."""
    if _is_system_dir(path):
        raise PurgeRefusedError(path, "ده مجلد نظام، مش مشروع")
    if len(path.parts) < MIN_PARTS:
        raise PurgeRefusedError(path, f"مسار أقصر من {MIN_PARTS} أجزاء، غالبًا مش مشروع")
    home = Path.home()
    if path == home or home.is_relative_to(path):
        raise PurgeRefusedError(path, "ده مجلد المستخدم أو أبوه، مش مشروع")


def _scrub_recent(recent_file: Path, root: Path) -> int:
    """Drop the project's entries from the recent-projects list; return how many."""
    if not recent_file.exists():
        return 0
    payload = json.loads(recent_file.read_text(encoding="utf-8"))
    if not isinstance(payload, list):
        return 0
    kept_entries: list[Any] = []
    dropped = 0
    for entry in payload:
        candidate = entry.get("path") if isinstance(entry, dict) else entry
        if isinstance(candidate, str) and _is_inside(Path(candidate), root):
            dropped += 1
            continue
        kept_entries.append(entry)
    if dropped:
        staging = recent_file.with_suffix(recent_file.suffix + ".tmp")
        staging.write_text(json.dumps(kept_entries, ensure_ascii=False, indent=2), encoding="utf-8")
        staging.replace(recent_file)
    return dropped


def _is_inside(candidate: Path, root: Path) -> bool:
    """True when ``candidate`` is the project root or sits under it."""
    try:
        resolved = candidate.expanduser().absolute()
    except OSError:  # pragma: no cover - absolute() does not raise on POSIX
        return False
    return resolved == root or resolved.is_relative_to(root)
