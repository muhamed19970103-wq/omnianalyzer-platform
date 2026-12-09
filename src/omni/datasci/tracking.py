"""An append-only log of experiments: every run, its inputs and its score.

A score without its inputs is a claim nobody can check, so a run records the
parameters it used and the metrics it produced together, and the log never
rewrites an earlier run: a correction is a new run. Ordering is the order the
runs were logged, not the order the scores happened to sort into, so two readers
of the same file see the same thing. A metric that is not a finite number is
refused rather than stored as NaN, and comparing two runs returns both figures
and their difference, never a bare winner.
"""

from __future__ import annotations

import json
import math
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

__all__ = [
    "ExperimentError",
    "Run",
    "RunLog",
    "best_run",
    "compare_runs",
    "read_log",
]

STATUS_OK = "ok"
STATUS_FAILED = "failed"


class ExperimentError(ValueError):
    """Raised when a run or a log cannot be recorded honestly."""


def _number(value: Any, field_name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ExperimentError(f"metric {field_name!r} must be a number, got {type(value).__name__}")
    number = float(value)
    if not math.isfinite(number):
        raise ExperimentError(f"metric {field_name!r} is not finite ({value!r})")
    return number


def _params(params: Mapping[str, Any] | None) -> dict[str, Any]:
    if params is None:
        return {}
    if not isinstance(params, Mapping):
        raise ExperimentError("params must be a mapping")
    clean: dict[str, Any] = {}
    for key, value in params.items():
        if isinstance(value, float) and not math.isfinite(value):
            raise ExperimentError(f"param {key!r} is not finite ({value!r})")
        clean[str(key)] = value
    return clean


@dataclass(frozen=True)
class Run:
    """One experiment: what was tried, what it scored, and how it ended."""

    run_id: str
    name: str
    params: Mapping[str, Any] = field(default_factory=dict)
    metrics: Mapping[str, float] = field(default_factory=dict)
    status: str = STATUS_OK
    notes: str = ""

    def __post_init__(self) -> None:
        """Refuse an empty id, an unknown status, and a metric that is not a number."""
        if not self.run_id:
            raise ExperimentError("a run needs an id")
        if self.status not in (STATUS_OK, STATUS_FAILED):
            raise ExperimentError(
                f"unknown status {self.status!r}; use {STATUS_OK!r} or {STATUS_FAILED!r}"
            )
        object.__setattr__(self, "params", _params(self.params))
        object.__setattr__(
            self,
            "metrics",
            {str(key): _number(value, str(key)) for key, value in dict(self.metrics).items()},
        )

    def to_dict(self) -> dict[str, Any]:
        """Canonical, JSON-safe form."""
        return {
            "run_id": self.run_id,
            "name": self.name,
            "params": dict(self.params),
            "metrics": dict(self.metrics),
            "status": self.status,
            "notes": self.notes,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> Run:
        """Rebuild a run from its stored form, refusing a broken record."""
        try:
            return cls(
                run_id=str(raw["run_id"]),
                name=str(raw["name"]),
                params=dict(raw.get("params") or {}),
                metrics=dict(raw.get("metrics") or {}),
                status=str(raw.get("status") or STATUS_OK),
                notes=str(raw.get("notes") or ""),
            )
        except (KeyError, TypeError) as error:
            raise ExperimentError(f"stored run is not readable: {error}") from error


@dataclass
class RunLog:
    """Runs in the order they were logged, with an append-only write to disk."""

    path: Path | None = None
    runs: list[Run] = field(default_factory=list)

    def log(
        self,
        name: str,
        *,
        params: Mapping[str, Any] | None = None,
        metrics: Mapping[str, float] | None = None,
        status: str = STATUS_OK,
        notes: str = "",
        run_id: str | None = None,
    ) -> Run:
        """Record one run and return it; an existing id is refused, never overwritten."""
        chosen = run_id or f"run-{len(self.runs) + 1:04d}"
        if any(run.run_id == chosen for run in self.runs):
            raise ExperimentError(f"run {chosen!r} is already logged; log a new run instead")
        run = Run(
            run_id=chosen,
            name=name,
            params=dict(params or {}),
            metrics=dict(metrics or {}),
            status=status,
            notes=notes,
        )
        self.runs.append(run)
        self._write()
        return run

    def get(self, run_id: str) -> Run:
        """The run with this id, or a refusal that names the ids that do exist."""
        for run in self.runs:
            if run.run_id == run_id:
                return run
        known = ", ".join(run.run_id for run in self.runs) or "none"
        raise ExperimentError(f"no run {run_id!r}; logged runs: {known}")

    def metric(self, run_id: str, metric: str) -> float:
        """One run's score for one metric, refused by name when it was not recorded."""
        run = self.get(run_id)
        if metric not in run.metrics:
            recorded = ", ".join(sorted(run.metrics)) or "none"
            raise ExperimentError(f"run {run_id!r} has no metric {metric!r}; recorded: {recorded}")
        return run.metrics[metric]

    def to_dict(self) -> dict[str, Any]:
        """Canonical, JSON-safe form of the whole log."""
        return {"schema_version": 1, "runs": [run.to_dict() for run in self.runs]}

    def _write(self) -> None:
        if self.path is None:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(
            json.dumps(self.to_dict(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )


def read_log(path: str | Path) -> RunLog:
    """Read a log written by :meth:`RunLog.log`; a missing file is an empty log."""
    file_path = Path(path)
    if not file_path.is_file():
        return RunLog(path=file_path)
    try:
        raw = json.loads(file_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise ExperimentError(f"{file_path} is not readable JSON: {error}") from error
    runs = [Run.from_dict(item) for item in raw.get("runs") or ()]
    seen: set[str] = set()
    for run in runs:
        if run.run_id in seen:
            raise ExperimentError(f"{file_path} repeats run id {run.run_id!r}")
        seen.add(run.run_id)
    return RunLog(path=file_path, runs=runs)


def best_run(log: RunLog, metric: str, *, higher_is_better: bool = True) -> Run:
    """The run with the best recorded score; a tie keeps the earlier run."""
    scored = [run for run in log.runs if metric in run.metrics]
    if not scored:
        raise ExperimentError(f"no run recorded metric {metric!r}")
    pick = max if higher_is_better else min
    target = pick(run.metrics[metric] for run in scored)
    return next(run for run in scored if run.metrics[metric] == target)


def compare_runs(
    log: RunLog, first: str, second: str, metric: str, *, higher_is_better: bool = True
) -> dict[str, Any]:
    """Both scores and their difference, so the comparison can be checked.

    Which run is better follows the direction the caller states: the log does not
    guess whether a metric is a score to raise or an error to lower.
    """
    left = log.metric(first, metric)
    right = log.metric(second, metric)
    difference = right - left
    if difference == 0:
        better = ""
    elif (difference > 0) == higher_is_better:
        better = second
    else:
        better = first
    return {
        "metric": metric,
        "higher_is_better": higher_is_better,
        first: left,
        second: right,
        "difference": difference,
        "better": better,
    }
