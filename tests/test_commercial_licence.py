"""The trial and the licence file, read the way the application reads them.

Every case fixes ``today`` explicitly, so the tests say what happens on a given
day instead of depending on the day they run.
"""

from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path

from omni.commercial import TRIAL_DAYS, LicenceState, read_licence, write_licence, write_trial

TODAY = date(2026, 12, 8)


def test_no_file_means_no_licence(tmp_path: Path) -> None:
    licence = read_licence(tmp_path / "licence.json", today=TODAY)
    assert licence.state is LicenceState.MISSING
    assert licence.usable is False


def test_a_new_trial_starts_with_every_day_available(tmp_path: Path) -> None:
    path = tmp_path / "licence.json"
    write_trial(path, started=TODAY)
    licence = read_licence(path, today=TODAY)
    assert licence.state is LicenceState.TRIAL
    assert licence.days_left == TRIAL_DAYS
    assert licence.usable is True
    assert str(TRIAL_DAYS) in licence.message_ar


def test_the_trial_counts_down_by_calendar_day(tmp_path: Path) -> None:
    path = tmp_path / "licence.json"
    write_trial(path, started=TODAY)
    assert read_licence(path, today=TODAY + timedelta(days=10)).days_left == TRIAL_DAYS - 10
    assert read_licence(path, today=TODAY + timedelta(days=TRIAL_DAYS - 1)).days_left == 1


def test_the_trial_expires_on_its_last_day(tmp_path: Path) -> None:
    path = tmp_path / "licence.json"
    write_trial(path, started=TODAY)
    licence = read_licence(path, today=TODAY + timedelta(days=TRIAL_DAYS))
    assert licence.state is LicenceState.EXPIRED
    assert licence.days_left == 0
    assert licence.usable is False


def test_a_clock_moved_backwards_does_not_restart_the_trial(tmp_path: Path) -> None:
    path = tmp_path / "licence.json"
    write_trial(path, started=TODAY)
    licence = read_licence(path, today=TODAY - timedelta(days=5))
    assert licence.state is LicenceState.TRIAL
    assert licence.days_left == TRIAL_DAYS


def test_starting_the_trial_twice_keeps_the_first_day(tmp_path: Path) -> None:
    """A second call cannot hand the installation twenty fresh days."""
    path = tmp_path / "licence.json"
    write_trial(path, started=TODAY)
    write_trial(path, started=TODAY + timedelta(days=20))
    licence = read_licence(path, today=TODAY + timedelta(days=20))
    assert licence.days_left == TRIAL_DAYS - 20


def test_an_active_licence_names_its_holder_and_its_end(tmp_path: Path) -> None:
    path = tmp_path / "licence.json"
    write_licence(
        path, holder="مكتب المحاسب", serial="OMNI-2026-0001", expires=TODAY + timedelta(days=365)
    )
    licence = read_licence(path, today=TODAY)
    assert licence.state is LicenceState.ACTIVE
    assert licence.holder == "مكتب المحاسب"
    assert licence.serial == "OMNI-2026-0001"
    assert licence.days_left == 365
    assert licence.usable is True


def test_a_licence_past_its_date_is_expired(tmp_path: Path) -> None:
    path = tmp_path / "licence.json"
    write_licence(path, holder="مكتب", serial="OMNI-2026-0002", expires=TODAY - timedelta(days=1))
    licence = read_licence(path, today=TODAY)
    assert licence.state is LicenceState.EXPIRED
    assert licence.usable is False


def test_a_hand_edited_file_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "licence.json"
    write_licence(path, holder="مكتب", serial="OMNI-2026-0003", expires=TODAY + timedelta(days=30))
    body = json.loads(path.read_text(encoding="utf-8"))
    body["expires"] = "2099-01-01"
    path.write_text(json.dumps(body), encoding="utf-8")
    licence = read_licence(path, today=TODAY)
    assert licence.state is LicenceState.INVALID
    assert licence.usable is False


def test_unreadable_and_unknown_files_are_refused_by_name(tmp_path: Path) -> None:
    broken = tmp_path / "broken.json"
    broken.write_text("{not json", encoding="utf-8")
    assert read_licence(broken, today=TODAY).state is LicenceState.INVALID

    old = tmp_path / "old.json"
    old.write_text(json.dumps({"version": 0, "kind": "trial"}), encoding="utf-8")
    assert read_licence(old, today=TODAY).state is LicenceState.INVALID

    other = tmp_path / "other.json"
    write_trial(other, started=TODAY)
    body = json.loads(other.read_text(encoding="utf-8"))
    body["kind"] = "something-else"
    other.write_text(json.dumps(body), encoding="utf-8")
    assert read_licence(other, today=TODAY).state is LicenceState.INVALID
