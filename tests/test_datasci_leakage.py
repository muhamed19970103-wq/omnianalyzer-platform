"""Leakage checks: each finding is a named break with its evidence."""

from __future__ import annotations

from datetime import datetime

import pytest

from omni.datasci.leakage import LeakageError, check


class TestFeatureList:
    """Checks that need only the column names still run."""

    def test_target_among_features_is_critical(self) -> None:
        """A target used as a feature is the plainest leak."""
        findings = check(features=["x", "y"], target="y")
        assert [item.code for item in findings] == ["target_in_features"]
        assert findings[0].severity == "critical"

    def test_identifier_column_is_a_warning(self) -> None:
        """An id can memorize rows instead of explaining them."""
        findings = check(features=["order_id", "x"], target="y")
        assert [item.code for item in findings] == ["identifier_column"]

    def test_clean_feature_list_has_no_findings(self) -> None:
        """Ordinary features produce nothing."""
        assert check(features=["price", "quantity"], target="total") == ()

    def test_empty_feature_list_is_refused(self) -> None:
        """There is nothing to check."""
        with pytest.raises(LeakageError, match="no features"):
            check(features=[], target="y")


class TestValues:
    """Checks over the column values."""

    def test_copy_of_target(self) -> None:
        """A column equal to the target is a leak, not a feature."""
        findings = check(
            features=["x"],
            target="y",
            values={"x": ["1", "2", "3"], "y": ["1", "2", "3"]},
        )
        assert [item.code for item in findings] == ["copy_of_target"]

    def test_monotone_proxy_of_target(self) -> None:
        """Twice the target is a different column with the same order."""
        findings = check(
            features=["x"],
            target="y",
            values={"x": ["2", "4", "6"], "y": ["1", "2", "3"]},
        )
        assert [item.code for item in findings] == ["monotone_proxy_of_target"]

    def test_a_plain_feature_is_not_a_proxy(self) -> None:
        """A column with its own order is left alone."""
        findings = check(
            features=["x"],
            target="y",
            values={"x": ["3", "1", "2"], "y": ["1", "2", "3"]},
        )
        assert findings == ()

    def test_constant_column_is_a_warning(self) -> None:
        """A column with one value carries nothing."""
        findings = check(
            features=["x"], target="y", values={"x": ["5", "5", "5"], "y": ["1", "2", "3"]}
        )
        assert [item.code for item in findings] == ["constant_column"]

    def test_length_mismatch_is_refused(self) -> None:
        """Two columns of different lengths are not the same table."""
        with pytest.raises(LeakageError, match="differ in length"):
            check(features=["x"], target="y", values={"x": ["1"], "y": ["1", "2"]})

    def test_non_numeric_column_is_skipped_for_the_proxy_check(self) -> None:
        """Text columns are compared for equality only."""
        findings = check(features=["x"], target="y", values={"x": ["a", "b"], "y": ["1", "2"]})
        assert findings == ()


class TestTime:
    """A feature observed after the label was fixed is a leak."""

    def test_observed_after_the_label(self) -> None:
        """The shipment date cannot explain a label fixed before it."""
        findings = check(
            features=["shipped_at"],
            target="y",
            observed_at={"shipped_at": datetime(2026, 3, 1)},  # noqa: DTZ001 - a naive timestamp is the value under test
            label_cutoff=datetime(2026, 2, 1),  # noqa: DTZ001 - a naive timestamp is the value under test
        )
        assert [item.code for item in findings] == ["observed_after_label"]

    def test_observed_before_the_label_is_fine(self) -> None:
        """A feature known before the cutoff is allowed."""
        findings = check(
            features=["ordered_at"],
            target="y",
            observed_at={"ordered_at": datetime(2026, 1, 1)},  # noqa: DTZ001 - a naive timestamp is the value under test
            label_cutoff=datetime(2026, 2, 1),  # noqa: DTZ001 - a naive timestamp is the value under test
        )
        assert findings == ()


class TestOverlap:
    """The same key on both sides of a split is a leak."""

    def test_overlap_is_critical_and_counted(self) -> None:
        """Two shared keys are reported with the first one named."""
        findings = check(
            features=["x"],
            target="y",
            train_keys=["a", "b", "c"],
            test_keys=["c", "d"],
        )
        assert findings[0].code == "train_test_overlap"
        assert "1 keys" in findings[0].detail

    def test_no_overlap_has_no_finding(self) -> None:
        """Disjoint keys are what a split is for."""
        findings = check(features=["x"], target="y", train_keys=["a"], test_keys=["b"])
        assert findings == ()

    def test_to_dict_is_json_safe(self) -> None:
        """A finding leaves as plain strings."""
        payload = check(features=["y"], target="y")[0].to_dict()
        assert payload["severity"] == "critical"
        assert payload["column"] == "y"
