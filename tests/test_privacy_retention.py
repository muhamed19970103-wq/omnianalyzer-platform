"""Retention: what the policy says about one artifact on one day.

The tests pin the clock, so the answers are about the policy and not about the
day the suite happened to run. The boundary case is here on purpose: an artifact
exactly at the retention age is still kept, because "30 days" that deletes on day
30 is a 29-day policy with a surprise in it.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from omni.core.exceptions import OmniValueError
from omni.security.retention import (
    DEFAULT_CRASH_DUMP_DAYS,
    DEFAULT_LOG_DAYS,
    ArtifactKind,
    RetainedArtifact,
    RetentionPolicy,
)

NOW = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)


def _artifact(kind: ArtifactKind, *, days_old: float, name: str = "x") -> RetainedArtifact:
    return RetainedArtifact(
        path=Path("/project") / name,
        kind=kind,
        last_modified=NOW - timedelta(days=days_old),
    )


def test_a_project_and_its_audit_trail_are_never_deleted_automatically() -> None:
    """The default policy keeps the two things a person owns."""
    policy = RetentionPolicy()
    assert policy.days_for(ArtifactKind.PROJECT) is None
    assert policy.days_for(ArtifactKind.AUDIT) is None
    assert not policy.is_due(_artifact(ArtifactKind.PROJECT, days_old=10_000), now=NOW)


def test_logs_expire_after_their_days() -> None:
    """A log one day past the window is due; a fresh one is not."""
    policy = RetentionPolicy()
    assert DEFAULT_LOG_DAYS == 30
    assert not policy.is_due(_artifact(ArtifactKind.LOG, days_old=1), now=NOW)
    assert policy.is_due(_artifact(ArtifactKind.LOG, days_old=DEFAULT_LOG_DAYS + 1), now=NOW)


def test_the_boundary_day_is_still_inside_the_window() -> None:
    """Exactly 30 days old is kept; one second more is due."""
    policy = RetentionPolicy(log_days=30)
    exact = RetainedArtifact(
        path=Path("/project/app.log"),
        kind=ArtifactKind.LOG,
        last_modified=NOW - timedelta(days=30),
    )
    assert not policy.is_due(exact, now=NOW)
    later = RetainedArtifact(
        path=Path("/project/app.log"),
        kind=ArtifactKind.LOG,
        last_modified=NOW - timedelta(days=30, seconds=1),
    )
    assert policy.is_due(later, now=NOW)


def test_none_means_keep_until_someone_deletes_it() -> None:
    """An explicit None is a decision, not a missing value."""
    policy = RetentionPolicy(log_days=None)
    assert not policy.is_due(_artifact(ArtifactKind.LOG, days_old=5_000), now=NOW)


def test_temp_files_are_due_as_soon_as_they_are_old() -> None:
    """The default for scratch space is zero days."""
    policy = RetentionPolicy()
    assert policy.is_due(_artifact(ArtifactKind.TEMP, days_old=0.001), now=NOW)


def test_crash_dumps_have_their_own_window() -> None:
    """Crash dumps do not inherit the log window by accident."""
    policy = RetentionPolicy(log_days=1, crash_dump_days=90)
    assert DEFAULT_CRASH_DUMP_DAYS == 30
    assert not policy.is_due(_artifact(ArtifactKind.CRASH_DUMP, days_old=60), now=NOW)


def test_a_negative_window_is_refused() -> None:
    """A negative number of days is a mistake, not a policy."""
    with pytest.raises(OmniValueError) as caught:
        RetentionPolicy(log_days=-1)
    assert caught.value.code == "OMNI-SEC-021"


def test_a_timestamp_without_a_timezone_is_refused() -> None:
    """An age needs a reference clock, and a naive one is not a clock."""
    with pytest.raises(OmniValueError) as caught:
        RetainedArtifact(
            path=Path("/project/x"),
            kind=ArtifactKind.LOG,
            last_modified=datetime(2026, 1, 1),  # noqa: DTZ001 - a naive value is the case under test
        )
    assert caught.value.code == "OMNI-SEC-020"


def test_due_returns_a_stable_order() -> None:
    """The report reads the same way twice."""
    policy = RetentionPolicy(log_days=1)
    artifacts = (
        _artifact(ArtifactKind.LOG, days_old=9, name="b.log"),
        _artifact(ArtifactKind.LOG, days_old=9, name="a.log"),
        _artifact(ArtifactKind.LOG, days_old=0, name="c.log"),
    )
    due = policy.due(artifacts, now=NOW)
    assert [item.path.name for item in due] == ["a.log", "b.log"]


def test_the_policy_serialises_for_a_report_header() -> None:
    """Every window appears in the dict, including the ones that never expire."""
    payload = RetentionPolicy().to_dict()
    assert set(payload) == {
        "project_days",
        "audit_days",
        "log_days",
        "crash_dump_days",
        "temp_days",
        "export_days",
    }
    assert payload["project_days"] is None
