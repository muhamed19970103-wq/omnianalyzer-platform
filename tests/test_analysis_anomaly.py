"""Anomaly detection rates on seeded data, with the reasons checked."""

from __future__ import annotations

from decimal import Decimal

import pytest

from omni.analysis.anomaly import (
    detect,
    detect_all,
    iqr_flags,
    mad_scale,
    measure_detection,
    modified_z_detection,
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


class TestUnmeasurableIsNotClean:
    """A detector that cannot measure says so, instead of reporting a clean column.

    The modified z-score divides by the median absolute deviation. When more than
    half the values are identical that deviation is zero, and the old code returned
    an empty tuple: the caller read "no anomalies" from a measurement that was never
    possible. A ledger where 95% of the lines are zero and a handful are 50,000 is
    exactly that shape, and it is exactly the ledger a reviewer needs the answer for.
    """

    MOSTLY_ZERO = [0.0] * 19 + [50_000.0]

    def test_a_zero_deviation_is_reported_as_unmeasurable(self) -> None:
        """The detection carries measurable=False and a written reason."""
        detection = modified_z_detection(self.MOSTLY_ZERO)
        assert detection.measurable is False
        assert "cannot be computed" in detection.reason
        assert detection.method == "modified_z_score"

    def test_the_values_off_the_median_are_listed_instead_of_nothing(self) -> None:
        """The one large line is named, not silently dropped."""
        detection = modified_z_detection(self.MOSTLY_ZERO)
        assert [flag.index for flag in detection.flags] == [19]
        assert "differs from the median" in detection.flags[0].reason

    def test_a_constant_column_has_no_scale_and_no_flags(self) -> None:
        """Nothing differs, so nothing is listed, and the reason still says why."""
        detection = modified_z_detection([5.0, 5.0, 5.0, 5.0])
        assert detection.flags == ()
        assert detection.measurable is False

    def test_the_flags_helper_still_returns_plain_flags(self) -> None:
        """Callers that only want the flags keep the old shape."""
        assert [flag.index for flag in modified_z_flags(self.MOSTLY_ZERO)] == [19]

    def test_the_z_score_on_a_constant_column_is_unmeasurable(self) -> None:
        """No spread means no distance to measure."""
        detection = detect_all([7.0, 7.0, 7.0, 7.0], methods=("z_score",))[0]
        assert detection.measurable is False
        assert "no spread" in detection.reason

    def test_the_fence_on_a_zero_range_is_unmeasurable(self) -> None:
        """The fences sit on the quartiles when the range is zero."""
        detection = detect_all([1.0, 1.0, 1.0, 1.0, 9.0], methods=("iqr_fence",))[0]
        assert detection.measurable is False
        assert "interquartile range is zero" in detection.reason

    def test_every_detector_reports_whether_it_could_measure(self) -> None:
        """Three detectors, three verdicts, on ordinary data."""
        detections = detect_all([*CLEAN, 40.0])
        assert len(detections) == 3
        assert all(detection.measurable for detection in detections)

    def test_the_measurement_report_carries_the_reason(self) -> None:
        """A detection rate with no measurement behind it is labelled as such."""
        report = measure_detection([0.0] * 19, {19: 50_000.0}, self.MOSTLY_ZERO)
        modified = report["by_method"]["modified_z_score"]
        assert modified["measurable"] is False
        assert modified["note"]

    def test_the_scale_is_the_median_and_the_median_deviation(self) -> None:
        """mad_scale returns the two numbers the score divides."""
        median, mad = mad_scale([1.0, 2.0, 3.0, 4.0, 100.0])
        assert median == 3.0
        assert mad == 1.0


class TestAMoneyAmountIsNotShownInScientificNotation:
    """مبلغ في نص عيب بيتقرا كرقم، وبيخرج من التحليل `Decimal` مش `float`.

    العيب المقاس: `:g` كان بيطبع مبلغ 9,000,000.00 كـ«9e+06» وحدود السياج
    1,234,557.89 كـ«1.23456e+06» — ست خانات معنوية بس، يعني الرقم اللي في نص
    العيب مش الرقم اللي في العمود.
    """

    def test_the_flagged_amount_is_quoted_with_its_thousands(self) -> None:
        """9,000,000.00 يتكتب «9,000,000»، وحدود السياج بمنزليتها الحقيقية."""
        amounts = [Decimal("1234567.89") + Decimal(index) for index in range(20)]
        amounts.append(Decimal("9000000.00"))

        flag = iqr_flags(amounts)[0]

        assert isinstance(flag.value, Decimal)
        assert flag.to_dict()["value"] == "9000000.00"
        assert "9,000,000" in flag.reason
        assert "1,234,557.89" in flag.reason
        assert "e+06" not in flag.reason
