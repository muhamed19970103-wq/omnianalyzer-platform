"""Baselines and validation that respects time.

A time-ordered question is split by time: every training row is older than
every test row, and a random split is refused by name rather than offered and
misused. A walk-forward run repeats that rule per fold, so each fold trains
only on what was known before it. Metrics are computed on Decimal inputs and
report their own count, so a metric can never be read without knowing how many
rows produced it.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

__all__ = [
    "ClassificationMetrics",
    "Fold",
    "RegressionMetrics",
    "Split",
    "SplitError",
    "classification_metrics",
    "majority_baseline",
    "mean_baseline",
    "random_split",
    "regression_metrics",
    "time_split",
    "walk_forward",
]


class SplitError(ValueError):
    """A split or a metric could not be produced from the inputs given."""


#: Two rows are the fewest that can sit on both sides of a split.
MIN_ROWS = 2


def _read(name: str, value: object) -> Decimal:
    """Read one number as an exact Decimal, refusing a float."""
    if isinstance(value, Decimal):
        return value
    if isinstance(value, float):
        raise SplitError(f"{name} is a float; pass a str or Decimal")
    try:
        return Decimal(str(value))
    except Exception as exc:
        raise SplitError(f"{name}={value!r} is not a number") from exc


def random_split(*_args: object, **_kwargs: object) -> None:
    """Refused on purpose: a random split leaks the future into the past.

    The function exists so the refusal is explicit and testable, and so a
    caller who reaches for a shuffle is stopped with the reason.
    """
    raise SplitError(
        "a random split is refused for time-ordered data; use time_split or walk_forward"
    )


@dataclass(frozen=True)
class Split:
    """Two disjoint, time-ordered sides and the moment they meet."""

    train: tuple[Mapping[str, Any], ...]
    test: tuple[Mapping[str, Any], ...]
    cut_at: Any

    def to_dict(self) -> dict[str, Any]:
        """Canonical, JSON-safe form: counts and the boundary only."""
        return {
            "train_rows": len(self.train),
            "test_rows": len(self.test),
            "cut_at": str(self.cut_at),
        }


def time_split(
    rows: Iterable[Mapping[str, Any]],
    *,
    time_key: str = "ts",
    test_fraction: str | Decimal = "0.2",
) -> Split:
    """Split by time so every training row is older than every test row.

    The rows are ordered by ``time_key`` first. A timestamp that falls exactly
    on the boundary and appears on both sides is refused, because the same
    moment cannot be both known and unknown.
    """
    fraction = _read("test_fraction", test_fraction)
    if not Decimal("0") < fraction < Decimal("1"):
        raise SplitError("test_fraction must be between 0 and 1 exclusive")
    ordered = sorted(rows, key=lambda row: row[time_key])
    if len(ordered) < MIN_ROWS:
        raise SplitError("a split needs at least two rows")
    cut_index = len(ordered) - max(1, int((len(ordered) * fraction).to_integral_value()))
    if cut_index <= 0 or cut_index >= len(ordered):
        raise SplitError("the fraction leaves one side empty")
    train = tuple(ordered[:cut_index])
    test = tuple(ordered[cut_index:])
    cut_at = train[-1][time_key]
    if any(row[time_key] == cut_at for row in test):
        raise SplitError(
            f"the boundary {cut_at!r} appears on both sides; move the cut between timestamps"
        )
    return Split(train=train, test=test, cut_at=cut_at)


@dataclass(frozen=True)
class Fold:
    """One walk-forward step: what it trained on, what it tested on."""

    index: int
    train_rows: int
    test_rows: int
    cut_at: Any

    def to_dict(self) -> dict[str, Any]:
        """Canonical, JSON-safe form."""
        return {
            "index": self.index,
            "train_rows": self.train_rows,
            "test_rows": self.test_rows,
            "cut_at": str(self.cut_at),
        }


def walk_forward(
    rows: Iterable[Mapping[str, Any]],
    *,
    time_key: str = "ts",
    folds: int = 3,
) -> tuple[Fold, ...]:
    """Expanding-window folds: fold k trains on everything before block k.

    Each block is one equal share of the rows after the first, so every fold
    has more history than the one before and none of them sees its own test
    rows.
    """
    if folds < 1:
        raise SplitError("folds must be at least 1")
    ordered = sorted(rows, key=lambda row: row[time_key])
    if len(ordered) < folds + 1:
        raise SplitError(f"{len(ordered)} rows cannot make {folds} folds")
    block = len(ordered) // (folds + 1)
    if block < 1:
        raise SplitError("rows are too few for the folds asked for")
    out: list[Fold] = []
    for index in range(folds):
        start = block * (index + 1)
        stop = len(ordered) if index == folds - 1 else block * (index + 2)
        train = ordered[:start]
        test = ordered[start:stop]
        out.append(
            Fold(
                index=index,
                train_rows=len(train),
                test_rows=len(test),
                cut_at=train[-1][time_key],
            )
        )
    return tuple(out)


@dataclass(frozen=True)
class RegressionMetrics:
    """Error measures with the row count that produced them."""

    n: int
    mae: Decimal
    rmse: Decimal
    mape: Decimal | None
    r2: Decimal | None

    def to_dict(self) -> dict[str, Any]:
        """Canonical, JSON-safe form."""
        return {
            "n": self.n,
            "mae": str(self.mae),
            "rmse": str(self.rmse),
            "mape": None if self.mape is None else str(self.mape),
            "r2": None if self.r2 is None else str(self.r2),
        }


def regression_metrics(
    actual: Sequence[object],
    predicted: Sequence[object],
    *,
    places: int = 6,
) -> RegressionMetrics:
    """MAE, RMSE, MAPE and R squared, each on exact decimals.

    MAPE is None when an actual value is zero, because a percentage of zero has
    no meaning; R squared is None when every actual value is identical, because
    there is no variance to explain.
    """
    if len(actual) != len(predicted):
        raise SplitError("actual and predicted differ in length")
    if not actual:
        raise SplitError("metrics need at least one row")
    truth = [_read("actual", value) for value in actual]
    guess = [_read("predicted", value) for value in predicted]
    quantum = Decimal(1).scaleb(-places)
    count = Decimal(len(truth))
    errors = [t - g for t, g in zip(truth, guess, strict=True)]
    mae = sum((abs(error) for error in errors), Decimal("0")) / count
    rmse = (sum((error * error for error in errors), Decimal("0")) / count).sqrt()
    mape: Decimal | None = None
    if all(value != Decimal("0") for value in truth):
        total = sum(
            (abs(error) / abs(value) for error, value in zip(errors, truth, strict=True)),
            Decimal("0"),
        )
        mape = (total / count * Decimal("100")).quantize(quantum, rounding=ROUND_HALF_UP)
    mean = sum(truth, Decimal("0")) / count
    spread = sum(((value - mean) ** 2 for value in truth), Decimal("0"))
    r2: Decimal | None = None
    if spread != Decimal("0"):
        residual = sum((error * error for error in errors), Decimal("0"))
        r2 = (Decimal("1") - residual / spread).quantize(quantum, rounding=ROUND_HALF_UP)
    return RegressionMetrics(
        n=len(truth),
        mae=mae.quantize(quantum, rounding=ROUND_HALF_UP),
        rmse=rmse.quantize(quantum, rounding=ROUND_HALF_UP),
        mape=mape,
        r2=r2,
    )


def mean_baseline(values: Sequence[object], *, places: int = 6) -> Decimal:
    """The mean of the training values: the baseline a model must beat."""
    if not values:
        raise SplitError("a baseline needs at least one training value")
    total = sum((_read("value", value) for value in values), Decimal("0"))
    quantum = Decimal(1).scaleb(-places)
    return (total / Decimal(len(values))).quantize(quantum, rounding=ROUND_HALF_UP)


def majority_baseline(labels: Sequence[str]) -> str:
    """The most frequent label, refusing a tie by naming the tied labels."""
    if not labels:
        raise SplitError("a baseline needs at least one training label")
    counts: dict[str, int] = {}
    for label in labels:
        counts[label] = counts.get(label, 0) + 1
    best = max(counts.values())
    winners = sorted(label for label, count in counts.items() if count == best)
    if len(winners) > 1:
        raise SplitError(f"the majority is a tie between {winners}; pick a rule")
    return winners[0]


@dataclass(frozen=True)
class ClassificationMetrics:
    """Counts and the four rates they imply, with the positive label named."""

    positive: str
    n: int
    true_positive: int
    false_positive: int
    true_negative: int
    false_negative: int
    accuracy: Decimal
    precision: Decimal | None
    recall: Decimal | None
    f1: Decimal | None

    def to_dict(self) -> dict[str, Any]:
        """Canonical, JSON-safe form."""
        return {
            "positive": self.positive,
            "n": self.n,
            "true_positive": self.true_positive,
            "false_positive": self.false_positive,
            "true_negative": self.true_negative,
            "false_negative": self.false_negative,
            "accuracy": str(self.accuracy),
            "precision": None if self.precision is None else str(self.precision),
            "recall": None if self.recall is None else str(self.recall),
            "f1": None if self.f1 is None else str(self.f1),
        }


def classification_metrics(
    actual: Sequence[str],
    predicted: Sequence[str],
    *,
    positive: str,
    places: int = 6,
) -> ClassificationMetrics:
    """Precision, recall and F1 for one declared positive label.

    A rate whose denominator is zero comes back as None rather than as zero,
    because a model that predicted no positives has no precision to report.
    """
    if len(actual) != len(predicted):
        raise SplitError("actual and predicted differ in length")
    if not actual:
        raise SplitError("metrics need at least one row")
    quantum = Decimal(1).scaleb(-places)
    tp = fp = tn = fn = 0
    for truth, guess in zip(actual, predicted, strict=True):
        if guess == positive and truth == positive:
            tp += 1
        elif guess == positive and truth != positive:
            fp += 1
        elif guess != positive and truth == positive:
            fn += 1
        else:
            tn += 1
    total = Decimal(len(actual))
    accuracy = (Decimal(tp + tn) / total).quantize(quantum, rounding=ROUND_HALF_UP)
    precision = None
    if tp + fp:
        precision = (Decimal(tp) / Decimal(tp + fp)).quantize(quantum, rounding=ROUND_HALF_UP)
    recall = None
    if tp + fn:
        recall = (Decimal(tp) / Decimal(tp + fn)).quantize(quantum, rounding=ROUND_HALF_UP)
    f1 = None
    if precision is not None and recall is not None and (precision + recall) != Decimal("0"):
        f1 = (Decimal(2) * precision * recall / (precision + recall)).quantize(
            quantum, rounding=ROUND_HALF_UP
        )
    return ClassificationMetrics(
        positive=positive,
        n=len(actual),
        true_positive=tp,
        false_positive=fp,
        true_negative=tn,
        false_negative=fn,
        accuracy=accuracy,
        precision=precision,
        recall=recall,
        f1=f1,
    )
