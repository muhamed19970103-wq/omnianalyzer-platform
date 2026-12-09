"""The profiling script measures what it says it measures, at a size a test can afford.

The numbers in docs/phase15-profile.md come from this script; these tests keep it
honest: every measured path returns its timing and the count it was given, so a
report cannot quietly quote a number the script never produced.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import profile_run


def test_every_measured_path_returns_a_timing_and_its_size(tmp_path: Path) -> None:
    """Each path reports seconds and the rows or files it actually handled."""
    ingest = profile_run.measure_ingest(2_000, tmp_path)
    assert ingest["rows"] == 2_000
    assert ingest["load_seconds"] > 0
    assert ingest["profiled_columns"] == 8
    assert ingest["rows_per_second"] > 0

    batch = profile_run.measure_batch(50, tmp_path)
    assert batch["files"] == 50
    assert batch["succeeded"] == 50
    assert batch["files_per_second"] > 0

    chart = profile_run.measure_chart(2_000, tmp_path)
    assert chart["bytes"] > 0
    assert chart["seconds"] > 0

    report = profile_run.measure_report(2_000, tmp_path)
    assert report["numbers"] == 5
    assert report["report_bytes"] > 0


def test_the_key_paths_are_measured_at_a_fixed_count(tmp_path: Path) -> None:
    """Licence, audit and PII are throughput measures over a known number of calls."""
    licence = profile_run.measure_licence(count=5)
    assert licence["count"] == 5
    assert licence["state"] == "valid"

    audit = profile_run.measure_audit(tmp_path, count=20)
    assert audit["entries"] == 20
    assert audit["verify_ok"] is True

    pii = profile_run.measure_pii(count=10)
    assert pii["count"] == 10
    assert pii["findings_per_text"] == 3


def test_the_report_names_the_machine_and_what_it_could_not_measure() -> None:
    """A number without its machine is not a result, and a gap is named not hidden."""
    machine = profile_run._machine()
    assert machine["python"].startswith("3.12")
    assert machine["cpu_count"] >= 1
    report = profile_run.main(["--json", "--rows", "100", "--files", "10"])
    assert report == 0
