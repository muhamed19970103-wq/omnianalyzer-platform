"""AutoML-style baselines for a time series, validated without peeking.

Candidates are simple and exact (Decimal): the mean, the last value, a seasonal
naive and a straight-line trend. They are compared by walk-forward error on the
earlier part of the series; the last share of the rows is held out and scored
once, for the winner only, so the number reported is not the number chosen on.
A series too short for the folds is refused, and a seasonal candidate is only
offered when a season length is declared and the data covers two seasons.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

__all__ = ["AutoMlError", "AutoMlReport", "CandidateScore", "select_baseline"]

MIN_HOLDOUT = 1
MIN_TRAIN = 3
MIN_SEASON = 2


class AutoMlError(ValueError):
    """Raised when the series cannot be validated honestly."""


Forecaster = Callable[[Sequence[Decimal], int], list[Decimal]]


def _mean(train: Sequence[Decimal], horizon: int) -> list[Decimal]:
    avg = sum(train, Decimal(0)) / len(train)
    return [avg] * horizon


def _last(train: Sequence[Decimal], horizon: int) -> list[Decimal]:
    return [train[-1]] * horizon


def _trend(train: Sequence[Decimal], horizon: int) -> list[Decimal]:
    n = len(train)
    xs = [Decimal(i) for i in range(n)]
    mx = sum(xs, Decimal(0)) / n
    my = sum(train, Decimal(0)) / n
    sxx = sum(((x - mx) ** 2 for x in xs), Decimal(0))
    slope = sum(((x - mx) * (y - my) for x, y in zip(xs, train, strict=True)), Decimal(0)) / sxx
    intercept = my - slope * mx
    return [intercept + slope * Decimal(n + h) for h in range(horizon)]


def _seasonal(season: int) -> Forecaster:
    def run(train: Sequence[Decimal], horizon: int) -> list[Decimal]:
        return [train[len(train) - season + (h % season)] for h in range(horizon)]

    return run


@dataclass(frozen=True)
class CandidateScore:
    """Walk-forward mean absolute error for one candidate."""

    name: str
    mae: Decimal
    folds: int


@dataclass(frozen=True)
class AutoMlReport:
    """The leaderboard, the winner, and its one held-out score."""

    leaderboard: tuple[CandidateScore, ...]
    winner: str
    holdout_mae: Decimal
    holdout_rows: int
    selection_rows: int

    def to_dict(self) -> dict[str, Any]:
        """Canonical, JSON-safe form."""
        return {
            "leaderboard": [
                {"name": c.name, "mae": str(c.mae), "folds": c.folds} for c in self.leaderboard
            ],
            "winner": self.winner,
            "holdout_mae": str(self.holdout_mae),
            "holdout_rows": self.holdout_rows,
            "selection_rows": self.selection_rows,
        }


def _dec(value: object, index: int) -> Decimal:
    if isinstance(value, float):
        raise AutoMlError(f"value {index} is a float; pass a str or Decimal")
    try:
        return Decimal(str(value))
    except Exception as exc:
        raise AutoMlError(f"value {index}={value!r} is not a number") from exc


def _mae(actual: Sequence[Decimal], predicted: Sequence[Decimal]) -> Decimal:
    return sum((abs(a - p) for a, p in zip(actual, predicted, strict=True)), Decimal(0)) / len(
        actual
    )


def select_baseline(
    series: Sequence[Mapping[str, Any]],
    *,
    time_key: str = "ts",
    value_key: str = "value",
    folds: int = 3,
    holdout_share: Decimal = Decimal("0.2"),
    season: int | None = None,
    places: int = 6,
) -> AutoMlReport:
    """Pick the baseline with the lowest walk-forward error, then score it once on held-out rows."""
    rows = sorted(series, key=lambda r: r[time_key])
    values = [_dec(r[value_key], i) for i, r in enumerate(rows)]
    holdout = max(MIN_HOLDOUT, int((Decimal(len(values)) * holdout_share).to_integral_value()))
    selection = values[: len(values) - holdout]
    if folds < 1 or len(selection) < MIN_TRAIN + folds:
        raise AutoMlError(f"{len(values)} rows are too few for {folds} folds and a held-out tail")
    candidates: dict[str, Forecaster] = {"mean": _mean, "last": _last, "trend": _trend}
    if season is not None:
        if season < MIN_SEASON or len(selection) < 2 * season:
            raise AutoMlError(
                "a seasonal candidate needs a season of at least 2 and two seasons of data"
            )
        candidates["seasonal_naive"] = _seasonal(season)
    block = (len(selection) - MIN_TRAIN) // folds
    if block < 1:
        raise AutoMlError("rows are too few for the folds asked for")
    quantum = Decimal(1).scaleb(-places)
    scores: list[CandidateScore] = []
    for name, forecaster in candidates.items():
        errors: list[Decimal] = []
        for k in range(folds):
            cut = MIN_TRAIN + block * k
            stop = len(selection) if k == folds - 1 else cut + block
            train, test = selection[:cut], selection[cut:stop]
            if name == "seasonal_naive" and season is not None and len(train) < season:
                continue
            errors.append(_mae(test, forecaster(train, len(test))))
        if not errors:
            continue
        scores.append(
            CandidateScore(
                name,
                (sum(errors, Decimal(0)) / len(errors)).quantize(quantum, ROUND_HALF_UP),
                len(errors),
            )
        )
    ranked = tuple(sorted(scores, key=lambda s: (s.mae, s.name)))
    winner = ranked[0].name
    tail = values[len(selection) :]
    held = _mae(tail, candidates[winner](selection, len(tail))).quantize(quantum, ROUND_HALF_UP)
    return AutoMlReport(ranked, winner, held, len(tail), len(selection))
