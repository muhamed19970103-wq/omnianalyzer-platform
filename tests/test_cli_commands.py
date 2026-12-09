"""Every command the headless CLI publishes, run against a real file.

The interface is not the only way into the engine, so each command here is
called the way a script would call it and then judged by what it left on disk.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from typer.testing import CliRunner

from omni.cli.main import app

runner = CliRunner()

HASH = re.compile(r"\b[0-9a-f]{64}\b")


def test_version_names_the_engine() -> None:
    """The first command anyone runs in a script: which build is this."""
    result = runner.invoke(app, ["version"])
    assert result.exit_code == 0
    assert "omni" in result.stdout
    assert "engine" in result.stdout


def test_schema_export_then_check_reports_no_drift(tmp_path: Path) -> None:
    """Exporting the schemas and checking them straight back finds nothing."""
    exported = runner.invoke(app, ["schema", "export", "--out", str(tmp_path)])
    assert exported.exit_code == 0, exported.stdout
    assert list(tmp_path.glob("*.json"))
    checked = runner.invoke(app, ["schema", "check", "--out", str(tmp_path)])
    assert checked.exit_code == 0, checked.stdout
    assert "up to date" in checked.stdout


def test_schema_check_fails_on_an_empty_folder(tmp_path: Path) -> None:
    """A folder with no schemas is drift, and the command says so with a non-zero code."""
    checked = runner.invoke(app, ["schema", "check", "--out", str(tmp_path / "empty")])
    assert checked.exit_code == 1
    assert "DRIFT" in checked.output


def test_store_put_get_round_trip_verifies_the_hash(tmp_path: Path) -> None:
    """A file goes in, comes back byte-identical, and the store counts it."""
    payload = tmp_path / "payload.bin"
    payload.write_bytes(b"omnianalyzer" * 64)
    root = tmp_path / "store"

    put = runner.invoke(app, ["store", "put", str(payload), "--root", str(root)])
    assert put.exit_code == 0, put.stdout
    keys = HASH.findall(put.stdout)
    assert keys, f"no content key in the output: {put.stdout}"

    back = tmp_path / "back.bin"
    got = runner.invoke(app, ["store", "get", keys[0], "--out", str(back), "--root", str(root)])
    assert got.exit_code == 0, got.stdout
    assert back.read_bytes() == payload.read_bytes()

    stats = runner.invoke(app, ["store", "stats", "--root", str(root)])
    assert stats.exit_code == 0
    counted = json.loads(stats.stdout)
    assert counted


def test_project_init_then_commit_a_csv_makes_a_version(tmp_path: Path) -> None:
    """A project made by the CLI takes a CSV as a new dataset version."""
    project = tmp_path / "proj"
    created = runner.invoke(app, ["project", "init", str(project), "--name", "اختبار"])
    assert created.exit_code == 0, created.stdout
    assert project.exists()

    table = tmp_path / "rows.csv"
    table.write_text("الاسم,المبلغ\nأ,10\nب,20\n", encoding="utf-8")
    committed = runner.invoke(
        app,
        ["project", "commit-csv", str(project), "--dataset", "ledger", "--csv", str(table)],
    )
    assert committed.exit_code == 0, committed.stdout
    version = json.loads(committed.stdout)
    assert version["rows"] == 2

    info = runner.invoke(app, ["project", "info", str(project)])
    assert info.exit_code == 0, info.stdout
    assert json.loads(info.stdout)


def test_bench_spill_measures_a_small_run(tmp_path: Path) -> None:
    """The bench command runs under a hard budget and reports what it measured."""
    report = runner.invoke(
        app,
        [
            "bench",
            "spill",
            "--rows",
            "5000",
            "--budget-mb",
            "16",
            "--workdir",
            str(tmp_path / "bench"),
        ],
    )
    assert report.exit_code == 0, report.stdout
    measured = json.loads(report.stdout)
    assert measured


def test_analyze_profile_reads_a_real_csv(tmp_path: Path) -> None:
    """A profile of every column, printed as JSON a script can read."""
    table = tmp_path / "rows.csv"
    table.write_text("الاسم,المبلغ\nأ,10\nب,20\nج,\n", encoding="utf-8")
    profiled = runner.invoke(app, ["analyze", "profile", str(table)])
    assert profiled.exit_code == 0, profiled.output
    report = json.loads(profiled.stdout)
    assert report["rows"] == 3
    assert report["columns"] == 2
    names = [column["name"] for column in report["profiles"]]
    assert names == ["الاسم", "المبلغ"]
    amount = report["profiles"][1]
    assert amount["nulls"] == 1


def test_chart_render_writes_a_file_from_a_csv(tmp_path: Path) -> None:
    """A chart is drawn without a window, and the spec carries the CSV's digest."""
    table = tmp_path / "rows.csv"
    table.write_text("day,amount\n2026-01-01,10\n2026-01-02,20\n", encoding="utf-8")
    out = tmp_path / "chart.png"
    drawn = runner.invoke(
        app,
        ["chart", "render", str(table), "--out", str(out), "--x", "day", "--y", "amount"],
    )
    assert drawn.exit_code == 0, drawn.output
    assert out.is_file()
    assert out.stat().st_size > 1000
    written = json.loads(drawn.stdout)
    assert written["chart_id"] == "cli:rows"
    assert len(written["dataset_hash"]) == 64


def test_chart_render_refuses_a_column_that_is_not_there(tmp_path: Path) -> None:
    """A wrong column name is refused with the columns that do exist."""
    table = tmp_path / "rows.csv"
    table.write_text("day,amount\n2026-01-01,10\n", encoding="utf-8")
    drawn = runner.invoke(
        app,
        [
            "chart",
            "render",
            str(table),
            "--out",
            str(tmp_path / "c.png"),
            "--x",
            "nope",
            "--y",
            "amount",
        ],
    )
    assert drawn.exit_code != 0
    assert "nope" in drawn.output
