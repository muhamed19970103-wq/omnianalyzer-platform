"""Baselines and time-respecting validation."""

from __future__ import annotations

from datetime import datetime, timedelta
from decimal import Decimal

import pytest

from omni.datasci.baseline import (
    SplitError,
    classification_metrics,
    majority_baseline,
    mean_baseline,
    random_split,
    regression_metrics,
    time_split,
    walk_forward,
)


def _rows(count: int) -> list[dict[str, object]]:
    start = datetime(2026, 1, 1)  # noqa: DTZ001 - a naive timestamp is the value under test
    return [{"ts": start + timedelta(days=index), "y": str(index)} for index in range(count)]


class TestTimeSplit:
    """The split is by time, and the boundary is not shared."""

    def test_test_rows_are_all_after_train_rows(self) -> None:
        """Eight rows train, two test, and the cut is the last train row."""
        split = time_split(_rows(10), test_fraction="0.2")
        assert len(split.train) == 8
        assert len(split.test) == 2
        assert split.cut_at == split.train[-1]["ts"]
        assert split.test[0]["ts"] > split.cut_at

    def test_rows_are_ordered_before_splitting(self) -> None:
        """An unsorted input is sorted, not trusted."""
        rows = list(reversed(_rows(10)))
        split = time_split(rows, test_fraction="0.2")
        assert split.train[0]["ts"] < split.train[-1]["ts"]

    def test_boundary_timestamp_on_both_sides_is_refused(self) -> None:
        """The same moment cannot be known and unknown at once."""
        rows = [
            {"ts": datetime(2026, 1, 1), "y": "0"},  # noqa: DTZ001 - a naive timestamp is the value under test
            {"ts": datetime(2026, 1, 2), "y": "1"},  # noqa: DTZ001 - a naive timestamp is the value under test
            {"ts": datetime(2026, 1, 2), "y": "2"},  # noqa: DTZ001 - a naive timestamp is the value under test
            {"ts": datetime(2026, 1, 3), "y": "3"},  # noqa: DTZ001 - a naive timestamp is the value under test
        ]
        with pytest.raises(SplitError, match="appears on both sides"):
            time_split(rows, test_fraction="0.5")

    def test_fraction_outside_the_open_interval_is_refused(self) -> None:
        """A fraction of zero or one leaves a side empty."""
        for fraction in ("0", "1", "1.5", "-0.2"):
            with pytest.raises(SplitError, match="between 0 and 1"):
                time_split(_rows(10), test_fraction=fraction)

    def test_two_rows_are_the_minimum(self) -> None:
        """One row cannot be split."""
        with pytest.raises(SplitError, match="at least two rows"):
            time_split(_rows(1))


class TestRandomSplit:
    """A shuffle is refused by name."""

    def test_random_split_is_refused(self) -> None:
        """The refusal explains what to use instead."""
        with pytest.raises(SplitError, match="random split is refused"):
            random_split()


class TestWalkForward:
    """Each fold trains only on what came before it."""

    def test_folds_expand(self) -> None:
        """Three folds over ten rows give 2/2, 4/2, 6/4."""
        folds = walk_forward(_rows(10), folds=3)
        assert [(fold.train_rows, fold.test_rows) for fold in folds] == [
            (2, 2),
            (4, 2),
            (6, 4),
        ]

    def test_each_cut_is_the_last_train_row(self) -> None:
        """The cut is a row, not a guess between rows."""
        rows = _rows(10)
        folds = walk_forward(rows, folds=3)
        assert folds[0].cut_at == rows[1]["ts"]

    def test_too_few_rows_are_refused(self) -> None:
        """Folds need rows to fill them."""
        with pytest.raises(SplitError, match="cannot make"):
            walk_forward(_rows(2), folds=3)

    def test_zero_folds_is_refused(self) -> None:
        """No fold is not a validation."""
        with pytest.raises(SplitError, match="at least 1"):
            walk_forward(_rows(10), folds=0)


class TestRegressionMetrics:
    """The error measures are exact decimals with their count."""

    def test_known_values(self) -> None:
        """Errors 0, 0, -1 give MAE 1/3 and RMSE sqrt(1/3)."""
        result = regression_metrics(["1", "2", "3"], ["1", "2", "4"])
        assert result.n == 3
        assert result.mae == Decimal("0.333333")
        assert result.rmse == Decimal("0.577350")
        assert result.r2 == Decimal("0.500000")

    def test_perfect_prediction(self) -> None:
        """A perfect fit has zero error and an R squared of one."""
        result = regression_metrics(["1", "2", "3"], ["1", "2", "3"])
        assert result.mae == Decimal("0.000000")
        assert result.r2 == Decimal("1.000000")

    def test_mape_is_none_when_an_actual_is_zero(self) -> None:
        """A percentage of zero has no meaning."""
        result = regression_metrics(["0", "2"], ["0", "2"])
        assert result.mape is None

    def test_r2_is_none_when_the_actuals_are_constant(self) -> None:
        """No variance means nothing to explain."""
        result = regression_metrics(["5", "5", "5"], ["4", "5", "6"])
        assert result.r2 is None

    def test_length_mismatch_is_refused(self) -> None:
        """Two lists of different lengths are not a comparison."""
        with pytest.raises(SplitError, match="differ in length"):
            regression_metrics(["1"], ["1", "2"])

    def test_empty_input_is_refused(self) -> None:
        """No rows means no metric."""
        with pytest.raises(SplitError, match="at least one row"):
            regression_metrics([], [])


class TestBaselines:
    """The baselines a model has to beat."""

    def test_mean_baseline(self) -> None:
        """The mean of 1, 2, 3 is 2."""
        assert mean_baseline(["1", "2", "3"]) == Decimal("2.000000")

    def test_mean_of_nothing_is_refused(self) -> None:
        """No values means no baseline."""
        with pytest.raises(SplitError, match="at least one training value"):
            mean_baseline([])

    def test_majority_baseline(self) -> None:
        """The most frequent label wins."""
        assert majority_baseline(["a", "b", "b"]) == "b"

    def test_majority_tie_is_refused(self) -> None:
        """A tie needs a rule, not a coin flip."""
        with pytest.raises(SplitError, match="tie between"):
            majority_baseline(["a", "b"])


class TestClassification:
    """Precision, recall and F1 come with their counts."""

    def test_counts_and_rates(self) -> None:
        """Two true positives, one false positive, recall one."""
        result = classification_metrics(["a", "b", "a"], ["a", "a", "a"], positive="a")
        assert (result.true_positive, result.false_positive) == (2, 1)
        assert result.precision == Decimal("0.666667")
        assert result.recall == Decimal("1.000000")
        assert result.f1 == Decimal("0.800000")

    def test_precision_is_none_when_nothing_was_predicted_positive(self) -> None:
        """No positive prediction means no precision to report."""
        result = classification_metrics(["a", "b"], ["b", "b"], positive="a")
        assert result.precision is None
        assert result.f1 is None
        assert result.recall == Decimal("0.000000")

    def test_to_dict_is_json_safe(self) -> None:
        """Every rate leaves as a string or null."""
        payload = classification_metrics(["a"], ["a"], positive="a").to_dict()
        assert payload["accuracy"] == "1.000000"
        assert payload["positive"] == "a"
