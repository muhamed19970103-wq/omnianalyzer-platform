"""Permutation importance, linear attribution, and comparable run records."""

from __future__ import annotations

from decimal import Decimal

import pytest

from omni.datasci.explain import (
    Experiment,
    ExplainError,
    canonical_json,
    compare,
    linear_attribution,
    permutation_importance,
    record,
    table,
)


def _mae(actual: list[Decimal], predicted: list[Decimal]) -> Decimal:
    total = sum((abs(a - p) for a, p in zip(actual, predicted, strict=True)), Decimal("0"))
    return total / Decimal(len(actual))


def _rows() -> list[dict[str, str]]:
    return [{"x": str(index), "y": str(index * 2)} for index in range(1, 7)]


def _predict_x(row: dict[str, object]) -> Decimal:
    return Decimal(str(row["x"]))


class TestPermutationImportance:
    """A feature that carries signal costs more when shuffled."""

    def test_the_used_feature_matters_and_the_unused_one_does_not(self) -> None:
        """Predicting from x, shuffling x hurts and shuffling y does not."""
        result = permutation_importance(
            _predict_x, _rows(), features=["x", "y"], target="y", metric=_mae, repeats=2
        )
        by_name = {item.feature: item for item in result}
        assert by_name["x"].delta > Decimal("0")
        assert by_name["y"].delta == Decimal("0.000000")

    def test_the_same_call_twice_gives_the_same_numbers(self) -> None:
        """The shuffle is seeded, so a report replays exactly."""
        first = permutation_importance(
            _predict_x, _rows(), features=["x"], target="y", metric=_mae, seed=7
        )
        second = permutation_importance(
            _predict_x, _rows(), features=["x"], target="y", metric=_mae, seed=7
        )
        assert [item.to_dict() for item in first] == [item.to_dict() for item in second]

    def test_a_missing_feature_is_refused(self) -> None:
        """A column the rows do not have cannot be shuffled."""
        with pytest.raises(ExplainError, match="is missing from row 0"):
            permutation_importance(_predict_x, _rows(), features=["z"], target="y", metric=_mae)

    def test_empty_rows_are_refused(self) -> None:
        """Nothing to shuffle."""
        with pytest.raises(ExplainError, match="at least one row"):
            permutation_importance(_predict_x, [], features=["x"], target="y", metric=_mae)


class TestLinearAttribution:
    """The parts add up to the prediction's difference from baseline."""

    def test_one_feature(self) -> None:
        """3 * (2 - 1) is 3."""
        parts = linear_attribution({"x": "3"}, {"x": "2"}, {"x": "1"})
        assert parts[0].contribution == Decimal("3.000000")

    def test_parts_sum_to_the_difference(self) -> None:
        """Two features' contributions sum to the whole change."""
        parts = linear_attribution({"x": "2", "z": "5"}, {"x": "3", "z": "1"}, {"x": "1", "z": "1"})
        assert sum((part.contribution for part in parts), Decimal("0")) == Decimal("4")

    def test_missing_coefficient_value_is_refused(self) -> None:
        """A skipped feature would stop the parts adding up."""
        with pytest.raises(ExplainError, match="missing from the row"):
            linear_attribution({"x": "1"}, {}, {"x": "1"})

    def test_missing_baseline_value_is_refused(self) -> None:
        """A baseline is required for every coefficient."""
        with pytest.raises(ExplainError, match="missing from the baseline"):
            linear_attribution({"x": "1"}, {"x": "1"}, {})

    def test_empty_coefficients_are_refused(self) -> None:
        """Nothing to attribute."""
        with pytest.raises(ExplainError, match="at least one coefficient"):
            linear_attribution({}, {"x": "1"}, {"x": "1"})


class TestExperimentRecord:
    """A run's id is the hash of its own content."""

    HASH = "b" * 64

    def _record(self, name: str = "rf", mae: str = "1.5") -> Experiment:
        return record(
            name,
            params={"n_estimators": 100},
            metrics={"mae": mae},
            dataset_sha256=self.HASH,
            created_at="2026-12-08T09:00:00",
        )

    def test_same_content_same_id(self) -> None:
        """Two identical records share an id, because the id is the content."""
        assert self._record().run_id == self._record().run_id

    def test_different_metric_different_id(self) -> None:
        """A changed number changes the id."""
        assert self._record().run_id != self._record(mae="1.6").run_id

    def test_hash_shape_is_checked(self) -> None:
        """A short or non-hex dataset hash is refused."""
        with pytest.raises(ExplainError, match="64 hexadecimal"):
            record(
                "rf",
                params={},
                metrics={"mae": "1"},
                dataset_sha256="abc",
                created_at="2026-12-08T09:00:00",
            )

    def test_float_metric_is_refused(self) -> None:
        """A float metric is not exact, so it never enters a record."""
        with pytest.raises(ExplainError, match="float"):
            record(
                "rf",
                params={},
                metrics={"mae": 1.5},
                dataset_sha256=self.HASH,
                created_at="2026-12-08T09:00:00",
            )

    def test_timestamp_must_be_iso(self) -> None:
        """A run says when it ran, in a form a machine reads."""
        with pytest.raises(ExplainError, match="not an ISO timestamp"):
            record(
                "rf",
                params={},
                metrics={"mae": "1"},
                dataset_sha256=self.HASH,
                created_at="yesterday",
            )

    def test_a_record_without_metrics_is_refused(self) -> None:
        """A run that reports nothing cannot be compared."""
        with pytest.raises(ExplainError, match="at least one metric"):
            record(
                "rf",
                params={},
                metrics={},
                dataset_sha256=self.HASH,
                created_at="2026-12-08T09:00:00",
            )


class TestCompare:
    """Comparison orders by one metric and shows every run."""

    HASH = "c" * 64

    def _runs(self) -> list[Experiment]:
        return [
            record(
                name,
                params={},
                metrics={"mae": mae},
                dataset_sha256=self.HASH,
                created_at="2026-12-08T09:00:00",
            )
            for name, mae in (("a", "2"), ("b", "1"), ("c", "3"))
        ]

    def test_ascending_puts_the_lowest_error_first(self) -> None:
        """For an error metric, lower is better."""
        ordered = compare(self._runs(), metric="mae", descending=False)
        assert [run.name for run in ordered] == ["b", "a", "c"]

    def test_descending_is_the_default(self) -> None:
        """The default suits a score, where higher is better."""
        ordered = compare(self._runs(), metric="mae")
        assert [run.name for run in ordered] == ["c", "a", "b"]

    def test_a_missing_metric_is_refused(self) -> None:
        """A run that does not report the metric cannot be ranked by it."""
        with pytest.raises(ExplainError, match="is missing from"):
            compare(self._runs(), metric="rmse")

    def test_nothing_to_compare_is_refused(self) -> None:
        """An empty list is not a comparison."""
        with pytest.raises(ExplainError, match="nothing to compare"):
            compare([], metric="mae")

    def test_table_lists_every_run(self) -> None:
        """The table is markdown with one row per run."""
        text = table(compare(self._runs(), metric="mae", descending=False))
        assert text.splitlines()[0].startswith("| run | name | dataset | mae |")
        assert text.count("\n") == 4

    def test_canonical_json_is_stable(self) -> None:
        """Sorted keys and no spaces make two equal payloads one text."""
        assert canonical_json({"b": 1, "a": 2}) == '{"a":2,"b":1}'
