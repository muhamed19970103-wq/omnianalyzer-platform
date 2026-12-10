"""How long each kind of artifact is kept, and whether one is due for deletion.

Retention is a policy a person can read: a number of days per kind of artifact,
or no number at all, which means "keep it until someone deletes it". The module
answers one question -- is this artifact due for deletion on this date -- from the
policy and the file's own timestamp, never from a clock it reads itself, so a
test can pin the date and the answer stays reproducible.

No legal period is decided here. Nothing in this module invents a number that a
law or a qualified professional is supposed to supply: the defaults are the
product's own behaviour, they are documented as such, and the caller sets what
the professional tells it to set. A policy that pretends to be a legal opinion is
worse than no policy, because it gets quoted.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from pathlib import Path
from typing import Any, Final

from omni.core.exceptions import OmniValueError

__all__ = [
    "DEFAULT_CRASH_DUMP_DAYS",
    "DEFAULT_LOG_DAYS",
    "ArtifactKind",
    "RetainedArtifact",
    "RetentionPolicy",
]

#: Logs are useful for a month of troubleshooting and then they are clutter.
DEFAULT_LOG_DAYS: Final[int] = 30

#: A crash dump is only worth keeping while the crash is being investigated.
DEFAULT_CRASH_DUMP_DAYS: Final[int] = 30


class ArtifactKind(StrEnum):
    """The kinds of file a project leaves behind, each with its own lifetime."""

    PROJECT = "project"
    AUDIT = "audit"
    LOG = "log"
    CRASH_DUMP = "crash_dump"
    TEMP = "temp"
    EXPORT = "export"


@dataclass(frozen=True, slots=True)
class RetainedArtifact:
    """One file or directory, with the date that decides its fate."""

    path: Path
    kind: ArtifactKind
    last_modified: datetime

    def __post_init__(self) -> None:
        """Refuse a timestamp without a timezone: an age needs a reference clock."""
        if self.last_modified.tzinfo is None:
            raise OmniValueError(
                "last_modified must carry a timezone",
                code="OMNI-SEC-020",
                context={"path": str(self.path), "kind": self.kind.value},
            )


@dataclass(frozen=True, slots=True)
class RetentionPolicy:
    """Days to keep, per kind; ``None`` means never delete automatically.

    The defaults are the product's behaviour, not a legal requirement:
    ``project_days`` and ``audit_days`` are ``None`` because a project and its
    audit trail belong to the person who made them, and the two that expire are
    the ones nobody needs after a month.
    """

    project_days: int | None = None
    audit_days: int | None = None
    log_days: int | None = DEFAULT_LOG_DAYS
    crash_dump_days: int | None = DEFAULT_CRASH_DUMP_DAYS
    temp_days: int | None = 0
    export_days: int | None = None

    def __post_init__(self) -> None:
        """A negative number of days is a mistake, not a policy."""
        for name in (
            "project_days",
            "audit_days",
            "log_days",
            "crash_dump_days",
            "temp_days",
            "export_days",
        ):
            value = getattr(self, name)
            if value is not None and value < 0:
                raise OmniValueError(
                    "retention days cannot be negative",
                    code="OMNI-SEC-021",
                    context={"field": name, "value": value},
                )

    def days_for(self, kind: ArtifactKind) -> int | None:
        """The number of days this policy keeps ``kind``, or ``None`` for ever."""
        return {
            ArtifactKind.PROJECT: self.project_days,
            ArtifactKind.AUDIT: self.audit_days,
            ArtifactKind.LOG: self.log_days,
            ArtifactKind.CRASH_DUMP: self.crash_dump_days,
            ArtifactKind.TEMP: self.temp_days,
            ArtifactKind.EXPORT: self.export_days,
        }[kind]

    def is_due(self, artifact: RetainedArtifact, *, now: datetime) -> bool:
        """True when ``artifact`` is older than its kind's retention on ``now``.

        The boundary belongs to the keeper: an artifact exactly ``days`` old is
        still inside the window, and becomes due one second later.
        """
        days = self.days_for(artifact.kind)
        if days is None:
            return False
        if now.tzinfo is None:
            raise OmniValueError(
                "now must carry a timezone",
                code="OMNI-SEC-022",
                context={"now": now.isoformat()},
            )
        return now - artifact.last_modified > timedelta(days=days)

    def due(
        self, artifacts: tuple[RetainedArtifact, ...], *, now: datetime
    ) -> tuple[RetainedArtifact, ...]:
        """The artifacts due for deletion, in path order so a report is stable."""
        selected = [item for item in artifacts if self.is_due(item, now=now)]
        return tuple(sorted(selected, key=lambda item: str(item.path)))

    def to_dict(self) -> dict[str, Any]:
        """The policy as JSON, for a settings screen or a report header."""
        return {
            "project_days": self.project_days,
            "audit_days": self.audit_days,
            "log_days": self.log_days,
            "crash_dump_days": self.crash_dump_days,
            "temp_days": self.temp_days,
            "export_days": self.export_days,
        }
