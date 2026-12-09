"""Demo mode: the application running on sample data, and saying so.

A demonstration must never be mistaken for real work. This module keeps the one
fact that makes the difference: a marker file written beside the data that says
this folder is a demonstration, which sample project it came from, and when it
was made. The marker is plain JSON and travels with the folder, so a copy that
was moved to another machine still says what it is.

Nothing here imports Qt and nothing here generates data: the caller writes the
sample and this module records what it wrote, which is what lets the interface
show a banner without any of this code knowing how a window is built.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Final

__all__ = ["DEMO_VERSION", "MARKER_NAME", "DemoSession", "begin_session", "detect_session"]

#: Bumped when the marker's shape changes; an older or newer marker is not read.
DEMO_VERSION: Final = 1

#: The file that says a folder is a demonstration, written inside that folder.
MARKER_NAME: Final = "demo-session.json"


@dataclass(frozen=True)
class DemoSession:
    """One demonstration: where its data lives and which sample it shows."""

    root: Path
    project_id: str
    project_name: str
    files: tuple[str, ...]
    created_at: str
    read_only: bool = True

    @property
    def marker(self) -> Path:
        """The marker file this session is recorded in."""
        return self.root / MARKER_NAME

    def as_payload(self) -> dict[str, Any]:
        """The session as plain data, ready to be written or shown."""
        return {
            "demo_version": DEMO_VERSION,
            "project_id": self.project_id,
            "project_name": self.project_name,
            "files": list(self.files),
            "created_at": self.created_at,
            "read_only": self.read_only,
        }


def begin_session(
    root: Path | str,
    *,
    project_id: str,
    project_name: str,
    files: Sequence[str | Path],
    read_only: bool = True,
    now: datetime | None = None,
) -> DemoSession:
    """Record ``root`` as a demonstration of one sample project.

    File names are kept relative to the folder, so the marker stays true when
    the folder is copied somewhere else.
    """
    folder = Path(root)
    folder.mkdir(parents=True, exist_ok=True)
    moment = (now or datetime.now(UTC)).astimezone(UTC)
    session = DemoSession(
        root=folder,
        project_id=project_id,
        project_name=project_name,
        files=tuple(Path(item).name for item in files),
        created_at=moment.isoformat(),
        read_only=read_only,
    )
    session.marker.write_text(
        json.dumps(session.as_payload(), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return session


def detect_session(root: Path | str) -> DemoSession | None:
    """The demonstration this folder records, or ``None`` when it records none.

    A missing, unreadable, differently versioned or incomplete marker answers
    ``None`` instead of raising: the caller's question is whether this is a
    demonstration, and "it cannot be told" has to be allowed to mean "no".
    """
    folder = Path(root)
    try:
        raw = json.loads((folder / MARKER_NAME).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(raw, dict) or raw.get("demo_version") != DEMO_VERSION:
        return None
    project_id = raw.get("project_id")
    project_name = raw.get("project_name")
    if not isinstance(project_id, str) or not project_id.strip():
        return None
    if not isinstance(project_name, str):
        return None
    names = raw.get("files")
    files = tuple(str(item) for item in names) if isinstance(names, list) else ()
    created = raw.get("created_at")
    return DemoSession(
        root=folder,
        project_id=project_id,
        project_name=project_name,
        files=files,
        created_at=created if isinstance(created, str) else "",
        read_only=bool(raw.get("read_only", True)),
    )
