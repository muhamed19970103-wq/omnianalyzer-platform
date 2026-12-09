"""datasci reached the way a host reaches it: through its entry module only.

Each test names one capability and calls it from outside the package, so a
capability that exists but cannot be reached fails here rather than in a screen.
The last class is the closure: every public function the package defines is
either an entry or a documented absence, and no entry names something the
package does not have.
"""

from __future__ import annotations

import ast
import importlib
import pathlib
from datetime import datetime, timedelta
from decimal import Decimal

import pytest

from omni.datasci import entry

TABLE = entry.register()


def _rows(count: int) -> list[dict[str, object]]:
    """``count`` rows one day apart, the shape every baseline check reads."""
    start = datetime(2026, 1, 1)  # noqa: DTZ001 - a naive timestamp is the value under test
    return [{"ts": start + timedelta(days=index), "y": str(index)} for index in range(count)]


def _mae(actual: list[Decimal], predicted: list[Decimal]) -> Decimal:
    total = sum((abs(a - p) for a, p in zip(actual, predicted, strict=True)), Decimal("0"))
    return total / Decimal(len(actual))


def _predict_x(row: dict[str, object]) -> Decimal:
    return Decimal(str(row["x"]))


def _run(name: str, *args: object, **kwargs: object) -> object:
    """Call one capability by name, refusing a name the package does not expose."""
    return TABLE[name](*args, **kwargs)


class TestDatasciCapabilities:
    """One test per capability, each through the entry table."""

    def test_random_split_refuses_because_a_shuffle_leaks_the_future(self) -> None:
        """The refusal is the capability, so it is called and it raises."""
        with pytest.raises(ValueError, match="random"):
            _run("datasci.baseline.random_split")

    def test_time_split_puts_every_test_row_after_every_train_row(self) -> None:
        """Eight rows train, two test, and the cut is the last train row."""
        split = _run("datasci.baseline.time_split", _rows(10), test_fraction="0.2")
        assert len(split.train) == 8
        assert len(split.test) == 2
        assert split.test[0]["ts"] > split.cut_at

    def test_walk_forward_grows_each_training_window(self) -> None:
        """Each fold trains on more history than the one before it."""
        folds = _run("datasci.baseline.walk_forward", _rows(9), folds=3)
        assert len(folds) == 3
        assert [fold.index for fold in folds] == [0, 1, 2]
        assert [fold.train_rows for fold in folds] == sorted(fold.train_rows for fold in folds)
        assert all(fold.test_rows > 0 for fold in folds)

    def test_regression_metrics_reports_the_error_on_exact_decimals(self) -> None:
        """One wrong prediction of three rows gives a third of an error."""
        metrics = _run(
            "datasci.baseline.regression_metrics", ["1", "2", "3"], ["1", "2", "4"]
        ).to_dict()
        assert metrics["n"] == 3
        assert metrics["mae"] == "0.333333"
        assert metrics["mape"] is not None

    def test_mean_baseline_is_the_training_mean(self) -> None:
        """The baseline is the mean of what the model trained on."""
        assert _run("datasci.baseline.mean_baseline", ["1", "2", "3"]) == Decimal("2.000000")

    def test_majority_baseline_returns_the_frequent_label(self) -> None:
        """The frequent label is the answer."""
        assert _run("datasci.baseline.majority_baseline", ["a", "a", "b"]) == "a"

    def test_majority_baseline_refuses_a_tie_by_naming_both_labels(self) -> None:
        """A tie has no majority, and the refusal says so."""
        with pytest.raises(ValueError, match="tie"):
            _run("datasci.baseline.majority_baseline", ["a", "b"])

    def test_classification_metrics_names_the_positive_label(self) -> None:
        """Two of three predicted positives are right."""
        metrics = _run(
            "datasci.baseline.classification_metrics",
            ["yes", "no", "yes", "yes"],
            ["yes", "yes", "yes", "no"],
            positive="yes",
        )
        assert metrics.positive == "yes"
        assert metrics.true_positive == 2
        assert metrics.precision == Decimal("0.666667")

    def test_canonical_json_sorts_keys_and_drops_spaces(self) -> None:
        """One text per value, so two equal payloads hash alike."""
        assert _run("datasci.explain.canonical_json", {"b": 1, "a": 2}) == '{"a":2,"b":1}'

    def test_permutation_importance_shuffles_the_feature_that_carries_signal(self) -> None:
        """Shuffling x costs, shuffling y does not."""
        rows = [{"x": str(index), "y": str(index * 2)} for index in range(1, 7)]
        result = _run(
            "datasci.explain.permutation_importance",
            _predict_x,
            rows,
            features=["x", "y"],
            target="y",
            metric=_mae,
            repeats=2,
        )
        by_name = {item.feature: item for item in result}
        assert by_name["x"].delta > Decimal("0")
        assert by_name["y"].delta == Decimal("0.000000")

    def test_linear_attribution_splits_the_change_from_baseline(self) -> None:
        """3 * (2 - 1) is 3."""
        parts = _run("datasci.explain.linear_attribution", {"x": "3"}, {"x": "2"}, {"x": "1"})
        assert parts[0].contribution == Decimal("3.000000")

    def test_record_ids_a_run_by_its_own_content(self) -> None:
        """Same content, same id; a changed number changes the id."""
        first = _run(
            "datasci.explain.record",
            "rf",
            params={"n_estimators": 100},
            metrics={"mae": "1.5"},
            dataset_sha256="b" * 64,
            created_at="2026-12-09T09:00:00",
        )
        second = _run(
            "datasci.explain.record",
            "rf",
            params={"n_estimators": 100},
            metrics={"mae": "1.5"},
            dataset_sha256="b" * 64,
            created_at="2026-12-09T09:00:00",
        )
        other = _run(
            "datasci.explain.record",
            "rf",
            params={"n_estimators": 100},
            metrics={"mae": "1.6"},
            dataset_sha256="b" * 64,
            created_at="2026-12-09T09:00:00",
        )
        assert first.run_id == second.run_id
        assert first.run_id != other.run_id

    def test_compare_orders_runs_by_one_metric(self) -> None:
        """Ascending on mae puts the smaller error first."""

        def run(mae: str) -> object:
            return _run(
                "datasci.explain.record",
                "rf",
                params={},
                metrics={"mae": mae},
                dataset_sha256="b" * 64,
                created_at="2026-12-09T09:00:00",
            )

        ordered = _run(
            "datasci.explain.compare", [run("2.0"), run("1.0")], metric="mae", descending=False
        )
        assert [item.metrics["mae"] for item in ordered] == [Decimal("1.0"), Decimal("2.0")]

    def test_table_renders_the_runs_as_markdown(self) -> None:
        """The table is markdown a report can paste."""
        one = _run(
            "datasci.explain.record",
            "rf",
            params={},
            metrics={"mae": "1.0"},
            dataset_sha256="b" * 64,
            created_at="2026-12-09T09:00:00",
        )
        text = _run("datasci.explain.table", [one])
        assert "|" in text
        assert "mae" in text

    def test_leakage_check_finds_the_target_among_the_features(self) -> None:
        """The target among the features and an id column are both found."""
        findings = _run("datasci.leakage.check", features=["x", "amount_id"], target="x")
        codes = {finding.code for finding in findings}
        assert "target_in_features" in codes
        assert "identifier_column" in codes


class TestTheEntryIsTheWholePackage:
    """The closure: an unreachable function, or an invented one, fails the suite."""

    def test_every_public_function_in_the_package_is_an_entry(self) -> None:
        """Walk the package's own source and compare it with the table."""
        package = pathlib.Path(importlib.import_module("omni.datasci").__file__).parent
        defined: set[str] = set()
        for path in sorted(package.glob("*.py")):
            if path.name == "entry.py":
                continue
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in tree.body:
                is_public = isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                if is_public and not node.name.startswith("_"):
                    defined.add(f"datasci.{path.stem}.{node.name}")
        exposed = {capability.name for capability in entry.capabilities()}
        assert defined == exposed, f"not exposed: {sorted(defined - exposed)}"

    def test_no_entry_names_something_the_package_does_not_have(self) -> None:
        """Every entry resolves to the real object in the module it claims."""
        for capability in entry.capabilities():
            module = importlib.import_module(capability.module)
            function = capability.name.rsplit(".", 1)[-1]
            assert getattr(module, function) is capability.call, capability.name

    def test_every_public_class_is_either_an_entry_or_a_documented_absence(self) -> None:
        """No class slips in unaccounted."""
        package = pathlib.Path(importlib.import_module("omni.datasci").__file__).parent
        classes: set[str] = set()
        for path in sorted(package.glob("*.py")):
            if path.name == "entry.py":
                continue
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in tree.body:
                if isinstance(node, ast.ClassDef) and not node.name.startswith("_"):
                    classes.add(f"datasci.{path.stem}.{node.name}")
        exposed = {capability.name for capability in entry.capabilities()}
        documented = set(entry.NOT_CAPABILITIES)
        assert classes <= (exposed | documented), (
            f"unaccounted: {sorted(classes - exposed - documented)}"
        )
        assert not (documented & exposed), "a name cannot be both an entry and an absence"

    def test_names_are_unique_and_register_agrees_with_capabilities(self) -> None:
        """One name per capability, and the table matches the list."""
        names = [capability.name for capability in entry.capabilities()]
        assert len(names) == len(set(names))
        assert set(TABLE) == set(names)
        assert all(callable(call) for call in TABLE.values())

    def test_register_fills_a_registry_it_is_given(self) -> None:
        """A host's registry is filled and kept."""
        shared: dict[str, object] = {"someone.else": object()}
        filled = entry.register(shared)
        assert shared["someone.else"] is not None
        assert set(filled) <= set(shared)
        assert "datasci.leakage.check" in shared

    def test_resolve_refuses_a_name_the_package_does_not_have(self) -> None:
        """An unknown name is refused by name."""
        with pytest.raises(KeyError, match="not a datasci capability"):
            entry.resolve("datasci.baseline.shuffle")
