"""The support bundle carries the facts and the logs, and nothing else.

The promise that matters is the one about what is *not* in it: no workbook, no
ledger, no file the user opened. These tests open the archive and check exactly
what travelled.
"""

from __future__ import annotations

import json
import zipfile
from datetime import UTC, datetime
from pathlib import Path

from omni.commercial.support import (
    BUNDLE_VERSION,
    LOG_TAIL_BYTES,
    MANIFEST_NAME,
    SUMMARY_NAME,
    build_bundle,
    environment_facts,
)

NOW = datetime(2026, 12, 8, 12, 0, tzinfo=UTC)


def test_the_bundle_holds_a_manifest_a_summary_and_the_log(tmp_path: Path) -> None:
    log = tmp_path / "startup.log"
    log.write_text("OMNI-STARTUP-OK 0.1.0\n", encoding="utf-8")
    bundle = build_bundle(
        tmp_path / "bundle.zip", facts={"app_version": "0.1.0"}, logs=[log], now=NOW
    )
    with zipfile.ZipFile(bundle.path) as archive:
        names = set(archive.namelist())
        assert names == {MANIFEST_NAME, SUMMARY_NAME, "logs/startup.log"}
        manifest = json.loads(archive.read(MANIFEST_NAME))
        assert manifest["bundle_version"] == BUNDLE_VERSION
        assert manifest["created_at"] == NOW.isoformat()
        assert manifest["facts"]["app_version"] == "0.1.0"
        assert manifest["missing"] == []
        assert "OMNI-STARTUP-OK" in archive.read("logs/startup.log").decode("utf-8")
        summary = archive.read(SUMMARY_NAME).decode("utf-8")
        assert "app_version: 0.1.0" in summary
        assert "logs/startup.log" in summary


def test_a_missing_log_is_named_instead_of_silently_dropped(tmp_path: Path) -> None:
    bundle = build_bundle(
        tmp_path / "bundle.zip",
        facts={"app_version": "0.1.0"},
        logs=[tmp_path / "never-written.log"],
        now=NOW,
    )
    assert bundle.missing == ("never-written.log",)
    with zipfile.ZipFile(bundle.path) as archive:
        assert json.loads(archive.read(MANIFEST_NAME))["missing"] == ["never-written.log"]


def test_a_long_log_travels_as_its_end(tmp_path: Path) -> None:
    log = tmp_path / "long.log"
    log.write_text("start\n" + ("x" * (LOG_TAIL_BYTES * 2)) + "\nEND-OF-LOG\n", encoding="utf-8")
    bundle = build_bundle(tmp_path / "bundle.zip", facts={}, logs=[log], now=NOW)
    with zipfile.ZipFile(bundle.path) as archive:
        payload = archive.read("logs/long.log")
    assert len(payload) <= LOG_TAIL_BYTES
    assert b"END-OF-LOG" in payload


def test_only_the_named_files_travel(tmp_path: Path) -> None:
    """A file the caller did not name can never appear in the archive."""
    secret = tmp_path / "ledger.xlsx"
    secret.write_text("private", encoding="utf-8")
    log = tmp_path / "startup.log"
    log.write_text("ok\n", encoding="utf-8")
    bundle = build_bundle(tmp_path / "bundle.zip", facts={}, logs=[log], now=NOW)
    with zipfile.ZipFile(bundle.path) as archive:
        names = archive.namelist()
    assert all(name.startswith("logs/") or name in {MANIFEST_NAME, SUMMARY_NAME} for name in names)
    assert not any("ledger" in name for name in names)
    assert bundle.bytes_written > 0


def test_the_summary_says_what_it_does_not_contain(tmp_path: Path) -> None:
    bundle = build_bundle(tmp_path / "bundle.zip", facts={}, now=NOW)
    with zipfile.ZipFile(bundle.path) as archive:
        summary = archive.read(SUMMARY_NAME).decode("utf-8")
    assert "لا تحتوى على أي ملف بيانات للمستخدم" in summary


def test_environment_facts_name_the_build_not_the_person() -> None:
    facts = environment_facts("0.1.0")
    assert facts["app_version"] == "0.1.0"
    assert facts["bundle_version"] == str(BUNDLE_VERSION)
    assert "python" in facts
    assert "platform" in facts
    # nothing that identifies the user or a path on their disk
    assert not any(
        "/" in value or "\\" in value for key, value in facts.items() if key != "platform"
    )
