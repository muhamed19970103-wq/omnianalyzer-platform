"""The project file: the file the reader had open, and every decision they made.

A reviewer's decision is a record, not a note: closing the program used to take
the queue, the reasons and the whole review with it. This module writes one
readable JSON file beside the data, and reads it back with a check that matters
more than the rest: the file it was saved against must be the file on disk now.
A project carrying decisions over an older copy of a file is worse than no
project at all, so a changed file is reported, never silently accepted.

JSON and not SQLite: a review holds tens of decisions, not millions, and the
accountant and the auditor have to be able to open the file and read it. There
is no schema to migrate, and a plain text file diffs and backs up like any other.
"""

from __future__ import annotations

import getpass
import hashlib
import json
import logging
import os
import tempfile
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from omni.viz.dashboard import Bookmark

logger = logging.getLogger(__name__)

__all__ = [
    "FORMAT",
    "ProjectFile",
    "file_sha256",
    "load_project",
    "save_project",
    "verify_source",
]

#: The layout version of the file, so a later reader knows what it is holding.
FORMAT = 1

#: The suffix every project file carries.
SUFFIX = ".omniproj.json"


@dataclass
class Decision:
    """One review decision: what was decided, why, by whom, and when."""

    row: int
    column: str
    reason: str
    accepted: bool
    decided_at: str
    decided_by: str = ""

    def line(self) -> str:
        """The decision as one readable line."""
        verdict = "مقبول" if self.accepted else "مرفوض"
        return f"{verdict} · صف {self.row + 1:,} · {self.column} · {self.reason}"


@dataclass
class ProjectFile:
    """Everything a saved project holds."""

    source: str = ""
    source_hash: str = ""
    dataset: str = ""
    theme: str = "light"
    decisions: list[Decision] = field(default_factory=list)
    filters: dict[str, str] = field(default_factory=dict)
    chart: dict[str, Any] = field(default_factory=dict)
    #: العروض اللي القارئ حفظها على الداشبورد. ملف قديم اتكتب قبل المفتاح ده
    #: بيقرا بقائمة فاضية، فمشروع شغال مايتكسرش لما يتفتح بنسخة فيها العروض.
    bookmarks: list[Bookmark] = field(default_factory=list)
    saved_at: str = ""

    def to_dict(self) -> dict[str, Any]:
        """The file's own shape, as it is written."""
        return {
            "format": FORMAT,
            "source": self.source,
            "source_hash": self.source_hash,
            "dataset": self.dataset,
            "theme": self.theme,
            "filters": dict(self.filters),
            "chart": dict(self.chart),
            "saved_at": self.saved_at or _now(),
            "bookmarks": [bookmark.model_dump(mode="json") for bookmark in self.bookmarks],
            "decisions": [asdict(decision) for decision in self.decisions],
            "audit": [
                {
                    "at": decision.decided_at,
                    "by": decision.decided_by,
                    "action": "review_decision",
                    "row": decision.row,
                    "column": decision.column,
                    "accepted": decision.accepted,
                    "reason": decision.reason,
                }
                for decision in self.decisions
            ],
        }


def _now() -> str:
    """The moment, in the same shape the review screen writes."""
    return datetime.now(UTC).isoformat(timespec="seconds")


def file_sha256(path: str | Path) -> str:
    """The hash of a file's bytes, read in blocks so a big file is not loaded."""
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def save_project(path: str | Path, project: ProjectFile) -> Path:
    """Write the project as JSON, in one step, so a crash cannot leave half a file."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = project.to_dict()
    payload["saved_at"] = _now()
    text = json.dumps(payload, ensure_ascii=False, indent=2)
    handle, staging = tempfile.mkstemp(dir=str(target.parent), suffix=".tmp")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            stream.write(text + "\n")
        Path(staging).replace(target)
    except BaseException:
        Path(staging).unlink(missing_ok=True)
        raise
    return target


def load_project(path: str | Path) -> ProjectFile:
    """Read a project file back, or raise the reason it cannot be read."""
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or payload.get("format") != FORMAT:
        raise ValueError("الملف ده مش ملف مشروع بنعرفه")
    decisions = [
        Decision(
            row=int(item.get("row", 0)),
            column=str(item.get("column", "")),
            reason=str(item.get("reason", "")),
            accepted=bool(item.get("accepted", False)),
            decided_at=str(item.get("decided_at", "")),
            decided_by=str(item.get("decided_by", "")),
        )
        for item in payload.get("decisions", [])
    ]
    return ProjectFile(
        bookmarks=_bookmarks(payload.get("bookmarks")),
        source=str(payload.get("source", "")),
        source_hash=str(payload.get("source_hash", "")),
        dataset=str(payload.get("dataset", "")),
        theme=str(payload.get("theme", "light")),
        decisions=decisions,
        filters={str(key): str(value) for key, value in payload.get("filters", {}).items()},
        chart=dict(payload.get("chart", {})),
        saved_at=str(payload.get("saved_at", "")),
    )


def _bookmarks(raw: Any) -> list[Bookmark]:
    """العروض المحفوظة، والمشروع مايتكسرش بسبب عرض واحد بايظ.

    المفتاح مش موجود في الملفات القديمة، والقيمة اللي مش على شكل ``Bookmark``
    بتتخطى: عرض واحد تالف مايضيّعش المشروع كله.
    """
    if not isinstance(raw, list):
        return []
    found: list[Bookmark] = []
    for item in raw:
        try:
            found.append(Bookmark.model_validate(item))
        except Exception as exc:  # a broken bookmark is skipped, not fatal
            logger.warning("bookmark skipped: %s", exc)
            continue
    return found


def verify_source(project: ProjectFile) -> tuple[bool, str]:
    """Does the data file still hold the bytes the decisions were made on?

    ``(True, "")`` when it does. When it does not, the second value is the
    sentence the reader sees: the decisions belong to a different copy of the
    file, and putting them in front of the reader as if they were current is the
    one thing this check exists to prevent.
    """
    if not project.source:
        return True, ""
    path = Path(project.source)
    if not path.is_file():
        return False, f"الملف اللي المشروع ده اتحفظ عليه مش موجود: {path.name}"
    current = file_sha256(path)
    if current != project.source_hash:
        return False, (
            f"الملف «{path.name}» اتغيّر بعد ما اتحفظ المشروع، فقرارات المراجعة "
            "اللي فيه مش على البيانات اللي قدامك. افتح المشروع على نسخة الملف الأصلية."
        )
    return True, ""


def reviewer() -> str:
    """Who is deciding: the account the program runs under."""
    try:
        return getpass.getuser()
    except Exception:  # a machine with no user database still has a reviewer
        return ""
