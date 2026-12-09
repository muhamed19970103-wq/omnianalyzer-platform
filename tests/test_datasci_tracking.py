"""Experiment tracking: every run keeps its inputs, and the log never rewrites."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from omni.datasci.tracking import (
    STATUS_FAILED,
    ExperimentError,
    RunLog,
    best_run,
    compare_runs,
    read_log,
)


def _log(tmp_path: Path) -> RunLog:
    return RunLog(path=tmp_path / "runs.json")


def test_a_logged_run_keeps_its_params_and_its_score(tmp_path: Path) -> None:
    log = _log(tmp_path)
    run = log.log("mean", params={"window": 7}, metrics={"rmse": 12.5})
    assert run.run_id == "run-0001"
    assert run.params == {"window": 7}
    assert run.metrics == {"rmse": 12.5}


def test_the_log_is_read_back_in_the_order_it_was_written(tmp_path: Path) -> None:
    log = _log(tmp_path)
    log.log("mean", metrics={"rmse": 12.5})
    log.log("trend", metrics={"rmse": 9.25})
    log.log("seasonal", metrics={"rmse": 11.0})
    reloaded = read_log(tmp_path / "runs.json")
    assert [run.name for run in reloaded.runs] == ["mean", "trend", "seasonal"]
    assert [run.run_id for run in reloaded.runs] == ["run-0001", "run-0002", "run-0003"]


def test_an_existing_run_id_is_refused_not_overwritten(tmp_path: Path) -> None:
    log = _log(tmp_path)
    log.log("mean", run_id="baseline")
    with pytest.raises(ExperimentError, match="already logged"):
        log.log("mean again", run_id="baseline")


def test_a_metric_that_is_not_finite_is_refused(tmp_path: Path) -> None:
    log = _log(tmp_path)
    for bad in (float("nan"), float("inf"), float("-inf")):
        with pytest.raises(ExperimentError, match="not finite"):
            log.log("broken", metrics={"rmse": bad})


def test_a_metric_that_is_not_a_number_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ExperimentError, match="must be a number"):
        _log(tmp_path).log("broken", metrics={"rmse": "12.5"})


def test_an_unknown_run_is_refused_by_name_and_lists_what_exists(tmp_path: Path) -> None:
    log = _log(tmp_path)
    log.log("mean", metrics={"rmse": 1.0})
    with pytest.raises(ExperimentError, match="run-0001"):
        log.get("run-9999")


def test_a_metric_that_was_not_recorded_is_refused_by_name(tmp_path: Path) -> None:
    log = _log(tmp_path)
    log.log("mean", metrics={"rmse": 1.0})
    with pytest.raises(ExperimentError, match="mae"):
        log.metric("run-0001", "mae")


def test_the_best_run_follows_the_direction_it_was_given(tmp_path: Path) -> None:
    log = _log(tmp_path)
    log.log("mean", metrics={"accuracy": 0.81, "rmse": 12.5})
    log.log("trend", metrics={"accuracy": 0.88, "rmse": 9.25})
    assert best_run(log, "accuracy").name == "trend"
    assert best_run(log, "accuracy", higher_is_better=False).name == "mean"
    assert best_run(log, "rmse", higher_is_better=False).name == "trend"


def test_a_tie_keeps_the_earlier_run(tmp_path: Path) -> None:
    log = _log(tmp_path)
    log.log("first", metrics={"accuracy": 0.9})
    log.log("second", metrics={"accuracy": 0.9})
    assert best_run(log, "accuracy").name == "first"


def test_a_comparison_carries_both_scores_and_the_difference(tmp_path: Path) -> None:
    log = _log(tmp_path)
    log.log("mean", metrics={"rmse": 12.5})
    log.log("trend", metrics={"rmse": 9.25})
    result = compare_runs(log, "run-0001", "run-0002", "rmse", higher_is_better=False)
    assert result["run-0001"] == 12.5
    assert result["run-0002"] == 9.25
    assert result["difference"] == -3.25
    assert result["better"] == "run-0002"


def test_a_comparison_of_equal_scores_names_no_winner(tmp_path: Path) -> None:
    log = _log(tmp_path)
    log.log("a", metrics={"rmse": 3.0})
    log.log("b", metrics={"rmse": 3.0})
    assert compare_runs(log, "run-0001", "run-0002", "rmse", higher_is_better=False)["better"] == ""


def test_a_failed_run_is_kept_with_its_status(tmp_path: Path) -> None:
    log = _log(tmp_path)
    log.log("crashed", status=STATUS_FAILED, notes="out of memory")
    reloaded = read_log(tmp_path / "runs.json")
    assert reloaded.runs[0].status == STATUS_FAILED
    assert reloaded.runs[0].notes == "out of memory"


def test_an_unknown_status_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ExperimentError, match="unknown status"):
        _log(tmp_path).log("odd", status="finished")


def test_a_missing_file_reads_as_an_empty_log(tmp_path: Path) -> None:
    log = read_log(tmp_path / "nothing.json")
    assert log.runs == []


def test_a_file_with_a_repeated_run_id_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "runs.json"
    run = {
        "run_id": "run-0001",
        "name": "mean",
        "params": {},
        "metrics": {"rmse": 1.0},
        "status": "ok",
    }
    path.write_text(json.dumps({"schema_version": 1, "runs": [run, run]}), encoding="utf-8")
    with pytest.raises(ExperimentError, match="repeats run id"):
        read_log(path)


def test_a_file_that_is_not_json_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "runs.json"
    path.write_text("{not json", encoding="utf-8")
    with pytest.raises(ExperimentError, match="not readable JSON"):
        read_log(path)
