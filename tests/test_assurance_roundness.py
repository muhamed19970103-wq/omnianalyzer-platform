"""Round-number and threshold analysis."""

from __future__ import annotations

from decimal import Decimal

import pytest

from omni.assurance.roundness import roundness, threshold_clustering


class TestRoundness:
    """Exact multiples of a round base are counted and shown."""

    def test_multiples_of_a_thousand_are_counted(self) -> None:
        """1,000 and 2,000 are round; 1,500 is not."""
        report = roundness([1000, 2000, 1500, 12345])
        assert report.rounded == 2
        assert report.total == 4
        assert report.ratio == pytest.approx(0.5)

    def test_repeated_tails_are_ranked(self) -> None:
        """The tail of each round value is counted."""
        report = roundness([1000, 2000, 12000])
        assert report.repeated_tails[0] == ("00", 3)

    def test_decimals_are_compared_exactly(self) -> None:
        """A decimal multiple of the base counts; a binary float would miss it."""
        report = roundness([Decimal("1000.00"), Decimal("1000.01")])
        assert report.rounded == 1

    def test_zero_is_not_a_round_number(self) -> None:
        """Zero is blank, not evidence of invention."""
        assert roundness([0, 0, 500]).rounded == 0

    def test_a_small_base_is_refused(self) -> None:
        """A base below ten carries no meaning."""
        with pytest.raises(ValueError, match="at least ten"):
            roundness([10], base=5)

    def test_the_report_is_json_ready(self) -> None:
        """The dict form carries the ratio and the tails."""
        payload = roundness([1000, 2000]).to_dict()
        assert payload["ratio"] == 1.0
        assert payload["repeated_tails"] == [{"tail": "00", "count": 2}]


class TestThreshold:
    """Values pile up just below an approval limit."""

    def test_a_cluster_below_the_limit_is_visible(self) -> None:
        """Four values just under 10,000 against one above."""
        values = [9500, 9800, 9900, 9950, 10050]
        result = threshold_clustering(values, threshold="10000", window="1000")
        assert result["below"] == 4
        assert result["at_or_above"] == 1
        assert result["ratio"] == pytest.approx(4.0)

    def test_no_values_above_gives_a_ratio_of_the_below_count(self) -> None:
        """With nothing above, the ratio falls back to the count itself."""
        result = threshold_clustering([9900], threshold=Decimal("10000"), window=Decimal("100"))
        assert result["at_or_above"] == 0
        assert result["ratio"] == 1.0

    def test_a_window_of_zero_is_refused(self) -> None:
        """A zero window has no shape to measure."""
        with pytest.raises(ValueError, match="window must be positive"):
            threshold_clustering([1], threshold="10", window="0")
