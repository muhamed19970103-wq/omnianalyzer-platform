"""Explainability and experiment records that can be compared later.

Permutation importance answers one question honestly: how much worse does the
model get when this column's values are shuffled, so the column still looks
like itself but no longer matches its row? The shuffle is seeded, so the same
call twice gives the same numbers. Linear attribution splits a prediction's
difference from a baseline across features exactly, and the parts add up to the
whole. An experiment record is a canonical JSON document with a hash for its
run id, so two runs can be compared without trusting a filename.
"""

from __future__ import annotations

import hashlib
import json
import random
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

__all__ = [
    "Contribution",
    "Experiment",
    "ExplainError",
    "Importance",
    "canonical_json",
    "compare",
    "linear_attribution",
    "permutation_importance",
    "record",
    "table",
]


class ExplainError(ValueError):
    """An explanation or a record could not be produced from the inputs given."""


#: A SHA-256 digest is written as 64 hexadecimal characters.
SHA256_HEX = 64


def _read(name: str, value: object) -> Decimal:
    """Read one number as an exact Decimal, refusing a float."""
    if isinstance(value, Decimal):
        return value
    if isinstance(value, float):
        raise ExplainError(f"{name} is a float; pass a str or Decimal")
    try:
        return Decimal(str(value))
    except Exception as exc:
        raise ExplainError(f"{name}={value!r} is not a number") from exc


def canonical_json(payload: Any) -> str:
    """One JSON text per value: sorted keys, no spaces, no NaN."""
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


@dataclass(frozen=True)
class Importance:
    """One feature's cost when its values are shuffled."""

    feature: str
    baseline: Decimal
    permuted: Decimal
    delta: Decimal
    repeats: int

    def to_dict(self) -> dict[str, Any]:
        """Canonical, JSON-safe form."""
        return {
            "feature": self.feature,
            "baseline": str(self.baseline),
            "permuted": str(self.permuted),
            "delta": str(self.delta),
            "repeats": self.repeats,
        }


def permutation_importance(
    predict: Callable[[Mapping[str, Any]], object],
    rows: Sequence[Mapping[str, Any]],
    *,
    features: Sequence[str],
    target: str,
    metric: Callable[[Sequence[Decimal], Sequence[Decimal]], Decimal],
    seed: int = 0,
    repeats: int = 3,
    places: int = 6,
) -> tuple[Importance, ...]:
    """Shuffle each feature in turn and report the metric's change.

    ``metric`` must be an error measure, lower is better, so a positive delta
    means the feature was carrying signal. A feature missing from a row is
    refused by name rather than treated as empty.
    """
    if not rows:
        raise ExplainError("importance needs at least one row")
    if not features:
        raise ExplainError("importance needs at least one feature")
    if repeats < 1:
        raise ExplainError("repeats must be at least 1")
    for name in features:
        missing = [index for index, row in enumerate(rows) if name not in row]
        if missing:
            raise ExplainError(f"feature {name!r} is missing from row {missing[0]}")
    if any(target not in row for row in rows):
        raise ExplainError(f"target {target!r} is missing from a row")
    actual = [_read(target, row[target]) for row in rows]
    quantum = Decimal(1).scaleb(-places)
    baseline = _read("metric", metric(actual, [_read(target, predict(row)) for row in rows]))
    out: list[Importance] = []
    for position, name in enumerate(features):
        scores: list[Decimal] = []
        column = [row[name] for row in rows]
        for repeat in range(repeats):
            shuffled = list(column)
            # A seeded shuffle makes the same call replay exactly; this is
            # not a secret, so a general-purpose generator is the right tool.
            random.Random(seed + position * 1000 + repeat).shuffle(shuffled)  # noqa: S311
            mixed = [{**row, name: shuffled[index]} for index, row in enumerate(rows)]
            predicted = [_read(target, predict(row)) for row in mixed]
            scores.append(_read("metric", metric(actual, predicted)))
        average = (sum(scores, Decimal("0")) / Decimal(len(scores))).quantize(
            quantum, rounding=ROUND_HALF_UP
        )
        out.append(
            Importance(
                feature=name,
                baseline=baseline,
                permuted=average,
                delta=(average - baseline).quantize(quantum, rounding=ROUND_HALF_UP),
                repeats=repeats,
            )
        )
    return tuple(out)


@dataclass(frozen=True)
class Contribution:
    """One feature's exact share of a prediction's difference from baseline."""

    feature: str
    value: Decimal
    baseline: Decimal
    coefficient: Decimal
    contribution: Decimal

    def to_dict(self) -> dict[str, Any]:
        """Canonical, JSON-safe form."""
        return {
            "feature": self.feature,
            "value": str(self.value),
            "baseline": str(self.baseline),
            "coefficient": str(self.coefficient),
            "contribution": str(self.contribution),
        }


def linear_attribution(
    coefficients: Mapping[str, object],
    row: Mapping[str, object],
    baseline: Mapping[str, object],
    *,
    places: int = 6,
) -> tuple[Contribution, ...]:
    """Split ``sum(coefficient * (value - baseline))`` across the features.

    Every coefficient needs a value in the row and a value in the baseline; a
    missing one is refused by name, because a silently skipped feature would
    make the parts stop adding up to the whole.
    """
    if not coefficients:
        raise ExplainError("attribution needs at least one coefficient")
    quantum = Decimal(1).scaleb(-places)
    out: list[Contribution] = []
    for name, coefficient in coefficients.items():
        if name not in row:
            raise ExplainError(f"feature {name!r} is missing from the row")
        if name not in baseline:
            raise ExplainError(f"feature {name!r} is missing from the baseline")
        value = _read(f"row {name}", row[name])
        centre = _read(f"baseline {name}", baseline[name])
        weight = _read(f"coefficient {name}", coefficient)
        out.append(
            Contribution(
                feature=name,
                value=value,
                baseline=centre,
                coefficient=weight,
                contribution=(weight * (value - centre)).quantize(quantum, rounding=ROUND_HALF_UP),
            )
        )
    return tuple(out)


@dataclass(frozen=True)
class Experiment:
    """One run: what it was given, what it produced, and the data it saw."""

    run_id: str
    name: str
    params: dict[str, str]
    metrics: dict[str, Decimal]
    dataset_sha256: str
    created_at: str
    notes: str

    def to_dict(self) -> dict[str, Any]:
        """Canonical, JSON-safe form, including the run id."""
        return {
            "run_id": self.run_id,
            "name": self.name,
            "params": dict(self.params),
            "metrics": {key: str(value) for key, value in self.metrics.items()},
            "dataset_sha256": self.dataset_sha256,
            "created_at": self.created_at,
            "notes": self.notes,
        }


def record(
    name: str,
    *,
    params: Mapping[str, object],
    metrics: Mapping[str, object],
    dataset_sha256: str,
    created_at: str,
    notes: str = "",
) -> Experiment:
    """Build a run record whose id is the hash of its own content.

    The dataset hash is required and checked for shape, so a run always says
    which bytes produced it; two runs over different data cannot share an id.
    """
    if len(dataset_sha256) != SHA256_HEX or any(
        character not in "0123456789abcdef" for character in dataset_sha256.lower()
    ):
        raise ExplainError("dataset_sha256 must be 64 hexadecimal characters")
    if not metrics:
        raise ExplainError("a run record needs at least one metric")
    try:
        datetime.fromisoformat(created_at)
    except ValueError as exc:
        raise ExplainError(f"created_at {created_at!r} is not an ISO timestamp") from exc
    stored_params = {key: str(value) for key, value in params.items()}
    stored_metrics = {key: _read(key, value) for key, value in metrics.items()}
    payload = {
        "name": name,
        "params": stored_params,
        "metrics": {key: str(value) for key, value in stored_metrics.items()},
        "dataset_sha256": dataset_sha256.lower(),
        "created_at": created_at,
        "notes": notes,
    }
    run_id = hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest()
    return Experiment(
        run_id=run_id,
        name=name,
        params=stored_params,
        metrics=stored_metrics,
        dataset_sha256=dataset_sha256.lower(),
        created_at=created_at,
        notes=notes,
    )


def compare(
    experiments: Sequence[Experiment],
    *,
    metric: str,
    descending: bool = True,
) -> tuple[Experiment, ...]:
    """Order runs by one metric, refusing a run that does not report it."""
    if not experiments:
        raise ExplainError("nothing to compare")
    missing = [run.name for run in experiments if metric not in run.metrics]
    if missing:
        raise ExplainError(f"metric {metric!r} is missing from {missing}")
    return tuple(sorted(experiments, key=lambda run: run.metrics[metric], reverse=descending))


def table(experiments: Sequence[Experiment], *, metrics: Sequence[str] | None = None) -> str:
    """A markdown table of the runs, for a report, with every metric shown."""
    if not experiments:
        raise ExplainError("nothing to tabulate")
    names = list(metrics or sorted({key for run in experiments for key in run.metrics}))
    header = ["run", "name", "dataset", *names]
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    for run in experiments:
        cells = [run.run_id[:12], run.name, run.dataset_sha256[:12]]
        cells += [str(run.metrics[name]) if name in run.metrics else "" for name in names]
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)
