"""A demonstration records what it is, so it cannot pass for real data."""

from __future__ import annotations

import json
import shutil
from datetime import UTC, datetime
from pathlib import Path

from omni.commercial.demo import (
    DEMO_VERSION,
    MARKER_NAME,
    begin_session,
    detect_session,
)

NOW = datetime(2026, 12, 8, 15, 0, tzinfo=UTC)


def test_a_session_writes_a_marker_beside_the_data(tmp_path: Path) -> None:
    session = begin_session(
        tmp_path,
        project_id="ledger-sample",
        project_name="دفتر نموذجي",
        files=["ledger.csv"],
        now=NOW,
    )
    assert session.marker == tmp_path / MARKER_NAME
    raw = json.loads(session.marker.read_text(encoding="utf-8"))
    assert raw["demo_version"] == DEMO_VERSION
    assert raw["project_id"] == "ledger-sample"
    assert raw["project_name"] == "دفتر نموذجي"
    assert raw["files"] == ["ledger.csv"]
    assert raw["created_at"] == NOW.isoformat()
    assert raw["read_only"] is True


def test_the_session_reads_back_from_its_folder(tmp_path: Path) -> None:
    begin_session(
        tmp_path, project_id="sales-sample", project_name="مبيعات", files=["sales.xlsx"], now=NOW
    )
    found = detect_session(tmp_path)
    assert found is not None
    assert found.project_id == "sales-sample"
    assert found.project_name == "مبيعات"
    assert found.files == ("sales.xlsx",)
    assert found.read_only is True


def test_a_folder_with_no_marker_is_not_a_demonstration(tmp_path: Path) -> None:
    assert detect_session(tmp_path) is None


def test_a_marker_that_is_not_json_is_not_a_demonstration(tmp_path: Path) -> None:
    (tmp_path / MARKER_NAME).write_text("{ ليس ملفًا صالحًا", encoding="utf-8")
    assert detect_session(tmp_path) is None


def test_a_marker_from_another_version_is_not_trusted(tmp_path: Path) -> None:
    (tmp_path / MARKER_NAME).write_text(
        json.dumps({"demo_version": DEMO_VERSION + 1, "project_id": "x", "project_name": "x"}),
        encoding="utf-8",
    )
    assert detect_session(tmp_path) is None


def test_a_marker_without_a_project_is_not_a_demonstration(tmp_path: Path) -> None:
    (tmp_path / MARKER_NAME).write_text(
        json.dumps({"demo_version": DEMO_VERSION, "project_id": "  ", "project_name": "x"}),
        encoding="utf-8",
    )
    assert detect_session(tmp_path) is None


def test_the_marker_travels_with_the_folder(tmp_path: Path) -> None:
    session = begin_session(
        tmp_path / "here", project_id="stock-sample", project_name="مخزون", files=["stock.csv"]
    )
    elsewhere = tmp_path / "elsewhere"
    shutil.copytree(session.root, elsewhere)
    found = detect_session(elsewhere)
    assert found is not None
    assert found.project_id == "stock-sample"
    assert found.files == ("stock.csv",)
    assert found.root == elsewhere
