"""Anomaly detection rates on seeded data, with the reasons checked."""

from __future__ import annotations

import pytest

from omni.analysis.anomaly import (
    detect,
    iqr_flags,
    measure_detection,
    modified_z_flags,
    z_score_flags,
)

CLEAN = [10.0, 11.0, 9.0, 10.5, 9.5, 10.2, 9.8, 10.1, 9.9, 10.3, 10.4, 9.7]


class TestDetectors:
    """Each detector fires on the number it is defined by."""

    def test_a_far_value_is_flagged_by_the_z_score(self) -> None:
        """A planted 40 in a series around 10 is three or more deviations out."""
        values = [*CLEAN, 40.0]
        flags = z_score_flags(values)
        assert [flag.index for flag in flags] == [len(CLEAN)]
        assert "standard deviations" in flags[0].reason

    def test_the_modified_z_score_survives_a_second_outlier(self) -> None:
        """The median absolute deviation does not move much when two values are planted."""
        values = [*CLEAN, 40.0, 41.0]
        flags = modified_z_flags(values)
        assert {flag.index for flag in flags} >= {len(CLEAN), len(CLEAN) + 1}

    def test_the_fence_flags_a_value_outside_the_fences(self) -> None:
        """A value far outside the interquartile range is named with its distance."""
        values = [*CLEAN, 55.0]
        flags = iqr_flags(values)
        assert [flag.index for flag in flags] == [len(CLEAN)]
        assert "outside the fence" in flags[0].reason

    def test_a_flat_series_flags_nothing(self) -> None:
        """No spread means no z-score, and nothing is invented."""
        assert z_score_flags([5.0, 5.0, 5.0, 5.0]) == ()
        assert modified_z_flags([5.0, 5.0, 5.0, 5.0]) == ()

    def test_detect_merges_findings_by_index(self) -> None:
        """One flagged row appears once, whichever detectors fired."""
        flags = detect([*CLEAN, 40.0])
        assert len({flag.index for flag in flags}) == len(flags)
        assert all(flag.method in {"z_score", "modified_z_score", "iqr_fence"} for flag in flags)

    def test_an_unknown_method_is_refused(self) -> None:
        """A method that does not exist is a named error."""
        with pytest.raises(ValueError, match="unknown method"):
            detect(CLEAN, methods=("magic",))  # type: ignore[arg-type]

    def test_too_few_points_are_refused(self) -> None:
        """Two points cannot make a spread."""
        with pytest.raises(ValueError, match="three observations"):
            z_score_flags([1.0, 2.0])


class TestDetectionRate:
    """Seeded anomalies are counted, per method and overall."""

    def test_the_rate_is_measured_per_method(self) -> None:
        """Every planted anomaly is found by the merged detectors."""
        values = [*CLEAN, 40.0, 45.0]
        planted = {len(CLEAN): 40.0, len(CLEAN) + 1: 45.0}
        report = measure_detection(CLEAN, planted, values)
        assert report["planted"] == 2
        assert report["merged"]["detected"] == 2
        assert report["merged"]["rate"] == 1.0
        assert set(report["by_method"]) == {"z_score", "modified_z_score", "iqr_fence"}

    def test_false_positives_are_counted_separately(self) -> None:
        """A detector that fires on clean data is visible in the numbers."""
        values = [*CLEAN, 40.0]
        report = measure_detection(CLEAN, {len(CLEAN): 40.0}, values)
        assert report["by_method"]["z_score"]["false_positives"] == 0
