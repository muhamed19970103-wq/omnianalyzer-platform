"""The Phase 1 acceptance scenario, executed through the real CLI."""

from __future__ import annotations

import json
from pathlib import Path

from typer.testing import CliRunner

from omni.cli.main import app

SALES = Path(__file__).resolve().parents[1] / "examples" / "sales.csv"


def test_demo_json_reports_a_successful_replay() -> None:
    result = CliRunner().invoke(app, ["demo", "--json", "--csv", str(SALES)])
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload["replay"]["ok"] is True
    assert payload["replay"]["expected_hash"] == payload["replay"]["actual_hash"]
    assert len(payload["operations"]) == 5
    assert payload["operation_log"]["verified"] is True
    assert payload["audit"]["verified"] is True
    assert payload["trace"]["source_rows"]


def test_demo_human_output_mentions_the_trace() -> None:
    result = CliRunner().invoke(app, ["demo", "--csv", str(SALES)])
    assert result.exit_code == 0
    assert "مطابق" in result.output
    assert "صفوف المصدر" in result.output


def test_demo_with_missing_file_exits_nonzero() -> None:
    result = CliRunner().invoke(app, ["demo", "--csv", "does-not-exist.csv"])
    assert result.exit_code == 2
