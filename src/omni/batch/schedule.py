"""When a batch is due: a fixed interval, and a state file that remembers the last run.

Nothing here sleeps or starts a thread. A scheduler outside the program (Windows
Task Scheduler, cron) calls ``due`` and, when it answers yes, runs the batch and
calls ``mark_ran``. Keeping the clock outside means a restart loses nothing: the
last run lives in a file, and the answer is a pure function of it and the time.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path


@dataclass(frozen=True)
class Schedule:
    """Run a batch every ``every_minutes`` minutes."""

    name: str
    every_minutes: int

    def __post_init__(self) -> None:
        """Refuse an interval that would run constantly or never."""
        if self.every_minutes < 1:
            raise ValueError("every_minutes must be at least 1")
        if not self.name.strip():
            raise ValueError("a schedule needs a name")


@dataclass(frozen=True)
class ScheduleState:
    """When the schedule last ran, or ``None`` if it never has."""

    last_run: datetime | None = None


def _load(path: Path, name: str) -> ScheduleState:
    if not path.is_file():
        return ScheduleState()
    data = json.loads(path.read_text(encoding="utf-8"))
    raw = data.get(name)
    return ScheduleState(datetime.fromisoformat(raw) if raw else None)


def due(schedule: Schedule, state_file: str | Path, now: datetime | None = None) -> bool:
    """Whether the schedule should run at ``now``; a never-run schedule is due."""
    from omni.commercial.guards import require_schedule  # noqa: PLC0415 - see guards

    require_schedule()
    moment = now or datetime.now(UTC)
    last = _load(Path(state_file), schedule.name).last_run
    if last is None:
        return True
    return moment - last >= timedelta(minutes=schedule.every_minutes)


def mark_ran(schedule: Schedule, state_file: str | Path, now: datetime | None = None) -> None:
    """Record a run, keeping the other schedules in the same file."""
    path = Path(state_file)
    data = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    data[schedule.name] = (now or datetime.now(UTC)).isoformat()
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")
