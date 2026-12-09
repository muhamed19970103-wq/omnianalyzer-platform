"""Time-series cleaning and reliability arithmetic."""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

import pytest

from omni.engineering.reliability import availability, mtbf, reliability_at
from omni.engineering.series import clean


def _rows() -> list[dict]:
    return [
        {"at": "2026-01-01T00:00:00", "value": "10"},
        {"at": "2026-01-01T00:05:00", "value": "11"},
        {"at": "2026-01-01T00:05:00", "value": "99"},  # duplicate timestamp
        {"at": "2026-01-01T00:20:00", "value": "12"},  # gap of 15 minutes
        {"at": "2026-01-01T00:25:00", "value": "500"},  # out of range
        {"at": "2026-01-01T00:30:00", "value": "12"},
        {"at": "2026-01-01T00:35:00", "value": "12"},
    ]


class TestClean:
    """Each declared step reports what it changed."""

    def test_duplicate_keeps_first(self) -> None:
        """The second reading at the same timestamp is dropped and flagged."""
        report = clean(_rows(), max_gap=timedelta(minutes=10), min_value="0", max_value="100")
        step = next(item for item in report.steps if item["step"] == "duplicate_timestamp")
        assert step["changed"] == 1
        assert any(
            flag["step"] == "duplicate_timestamp" and flag["value"] == "99" for flag in report.flags
        )

    def test_gap_is_flagged_not_filled(self) -> None:
        """The 15-minute gap is flagged, and no row is invented."""
        report = clean(_rows(), max_gap=timedelta(minutes=10))
        gap = next(item for item in report.steps if item["step"] == "gap")
        assert gap["changed"] == 1
        assert gap["max_gap_seconds"] == 600.0

    def test_out_of_range_is_removed(self) -> None:
        """The 500 reading is removed when the range ends at 100."""
        report = clean(_rows(), min_value="0", max_value="100")
        assert next(item for item in report.steps if item["step"] == "out_of_range")["changed"] == 1
        assert all(value <= Decimal("100") for _, value in report.kept)

    def test_flat_run_is_flagged(self) -> None:
        """Two identical readings in a row of three are a flat run of 2."""
        report = clean(_rows(), flat_run=2)
        flat = next(item for item in report.steps if item["step"] == "flat_run")
        assert flat["changed"] == 1

    def test_outlier_is_flagged_not_removed(self) -> None:
        """An outlier is flagged and stays in the series."""
        rows = [{"at": f"2026-01-01T00:0{i}:00", "value": "10"} for i in range(5)]
        rows.append({"at": "2026-01-01T00:06:00", "value": "100"})
        report = clean(rows, outlier_sigma="2")
        outlier = next(item for item in report.steps if item["step"] == "outlier")
        assert outlier["changed"] >= 1
        assert any(value == Decimal("100") for _, value in report.kept)

    def test_empty_is_refused(self) -> None:
        """Nothing to clean has no answer."""
        with pytest.raises(ValueError, match="no rows"):
            clean([])

    def test_bad_timestamp_is_refused(self) -> None:
        """A timestamp that is not ISO is refused with its value."""
        with pytest.raises(ValueError, match="ISO timestamp"):
            clean([{"at": "yesterday", "value": "1"}])

    def test_float_value_is_refused(self) -> None:
        """A float reading is refused."""
        with pytest.raises(ValueError, match="float"):
            clean([{"at": "2026-01-01T00:00:00", "value": 1.5}])


class TestReliability:
    """Closed-form reliability numbers with their assumption stated."""

    def test_mtbf(self) -> None:
        """Intervals of 100, 200 and 300 hours give a mean of 200."""
        result = mtbf(["100", "200", "300"])
        assert result.value == Decimal("200.0000")
        assert result.unit == "hour"
        assert "معدل الفشل ثابت" in result.assumption_ar

    def test_reliability_at_one_mtbf(self) -> None:
        """R(1000) at MTBF 1000 is exp(-1) = 0.367879."""
        assert reliability_at("1000", mtbf_hours="1000").value == Decimal("0.367879")

    def test_reliability_at_zero_is_one(self) -> None:
        """R(0) is 1."""
        assert reliability_at("0", mtbf_hours="500").value == Decimal("1.000000")

    def test_availability(self) -> None:
        """MTBF 100 and MTTR 1 give 0.990099."""
        assert availability(mtbf_hours="100", mttr_hours="1").value == Decimal("0.990099")

    def test_negative_interval_is_refused(self) -> None:
        """A negative failure interval is refused."""
        with pytest.raises(ValueError, match="must be positive"):
            mtbf(["100", "-5"])

    def test_zero_mtbf_is_refused(self) -> None:
        """A zero MTBF cannot be divided by."""
        with pytest.raises(ValueError, match="mtbf must be positive"):
            reliability_at("10", mtbf_hours="0")

    def test_float_is_refused(self) -> None:
        """A float interval is refused."""
        with pytest.raises(ValueError, match="float"):
            mtbf([100.0])
