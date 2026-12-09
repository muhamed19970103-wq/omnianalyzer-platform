"""An update notice comes from a file, so these tests are about the file.

Nothing here reaches a network: the manifest is written by the test and read the
way the program reads it, including the versions it must refuse.
"""

from __future__ import annotations

import json
from pathlib import Path

from omni.commercial.updates import MANIFEST_VERSION, parse_version, read_notice


def _manifest(
    path: Path, version: str, notes: str = "ما الجديد", url: str = "https://example.invalid"
) -> Path:
    path.write_text(
        json.dumps(
            {
                "manifest_version": MANIFEST_VERSION,
                "version": version,
                "notes_ar": notes,
                "url": url,
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    return path


def test_no_manifest_means_no_claim(tmp_path: Path) -> None:
    notice = read_notice(tmp_path / "update.json", current="0.1.0")
    assert notice.state == "missing"
    assert notice.available is False


def test_a_newer_version_is_offered_with_its_notes(tmp_path: Path) -> None:
    path = _manifest(tmp_path / "update.json", "0.2.0", notes="إصلاح الطباعة")
    notice = read_notice(path, current="0.1.0")
    assert notice.state == "available"
    assert notice.available is True
    assert notice.newest == "0.2.0"
    assert notice.notes_ar == "إصلاح الطباعة"


def test_the_running_version_is_recognised_as_current(tmp_path: Path) -> None:
    path = _manifest(tmp_path / "update.json", "0.1.0")
    assert read_notice(path, current="0.1.0").state == "current"


def test_an_older_manifest_is_not_an_update(tmp_path: Path) -> None:
    path = _manifest(tmp_path / "update.json", "0.0.9")
    assert read_notice(path, current="0.1.0").state == "current"


def test_versions_compare_as_numbers_not_text(tmp_path: Path) -> None:
    assert parse_version("0.10.0") > parse_version("0.9.9")
    path = _manifest(tmp_path / "update.json", "0.10.0")
    assert read_notice(path, current="0.9.9").available is True


def test_a_version_that_is_not_numbers_is_refused(tmp_path: Path) -> None:
    assert parse_version("1.0.0-beta") is None
    path = _manifest(tmp_path / "update.json", "1.0.0-beta")
    assert read_notice(path, current="0.1.0").state == "invalid"


def test_an_unreadable_or_foreign_manifest_is_refused(tmp_path: Path) -> None:
    broken = tmp_path / "broken.json"
    broken.write_text("{not json", encoding="utf-8")
    assert read_notice(broken, current="0.1.0").state == "invalid"

    foreign = tmp_path / "foreign.json"
    foreign.write_text(json.dumps({"manifest_version": 99, "version": "9.9.9"}), encoding="utf-8")
    assert read_notice(foreign, current="0.1.0").state == "invalid"
