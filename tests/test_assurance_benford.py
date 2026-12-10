"""Benford's law: expected frequencies, chi-square against scipy, and the verdict."""

from __future__ import annotations

import json

import pytest
from scipy import stats

from omni.assurance.benford import (
    applies,
    benford_test,
    expected_distribution,
    leading_digits,
)


def log_uniform(count: int = 3000, decades: int = 6) -> list[float]:
    """Values spread evenly on a log scale, the shape Benford describes."""
    return [10 ** (decades * index / count) for index in range(count)]


class TestExpected:
    """The expected frequencies are the ones the law defines."""

    def test_first_digit_frequencies_match_the_formula(self) -> None:
        """log10(2) for digit 1 and log10(10/9) for digit 9."""
        expected = expected_distribution(1)
        assert expected[1] == pytest.approx(0.30103, abs=1e-5)
        assert expected[9] == pytest.approx(0.045757, abs=1e-6)

    def test_the_frequencies_sum_to_one(self) -> None:
        """A distribution that does not sum to one is wrong by construction."""
        assert sum(expected_distribution(1).values()) == pytest.approx(1.0)
        assert sum(expected_distribution(2).values()) == pytest.approx(1.0)

    def test_two_digit_frequencies_cover_ten_to_ninety_nine(self) -> None:
        """The two-digit table has ninety entries, from 10 to 99."""
        expected = expected_distribution(2)
        assert min(expected) == 10
        assert max(expected) == 99
        assert len(expected) == 90

    def test_a_zero_digit_count_is_refused(self) -> None:
        """Zero digits is not a Benford question."""
        with pytest.raises(ValueError, match="at least one"):
            expected_distribution(0)


class TestLeadingDigits:
    """Digit extraction handles signs, decimals and junk."""

    def test_signs_and_decimals_are_read(self) -> None:
        """A negative amount keeps its digits, and a fraction reads its first digit."""
        assert leading_digits(["123.45", "-987", "0.0042"]) == [1, 9, 4]

    def test_zero_and_junk_are_dropped(self) -> None:
        """Zero has no leading digit and text is not a number."""
        assert leading_digits(["0", "abc", ""]) == []

    def test_two_digits_are_read_when_asked(self) -> None:
        """The two-digit form reads 12 from 123.45."""
        assert leading_digits(["123.45"], 2) == [12]


class TestApplicability:
    """A column that cannot follow Benford is refused with its measured spread."""

    def test_a_narrow_column_is_refused(self) -> None:
        """Amounts between 900 and 1,100 span one order of magnitude, not three."""
        usable, reason = applies([900 + index for index in range(200)])
        assert usable is False
        assert "orders of magnitude" in reason

    def test_a_wide_column_is_accepted(self) -> None:
        """Values across six decades are shaped for the test."""
        usable, reason = applies(log_uniform(200))
        assert usable is True
        assert reason == ""

    def test_too_few_values_are_refused(self) -> None:
        """Fewer than a hundred positive values is not enough to test."""
        usable, reason = applies([1, 10, 100])
        assert usable is False
        assert "fewer than 100" in reason


class TestBenfordTest:
    """The test statistic agrees with scipy on the same counts."""

    def test_the_statistic_matches_scipy(self) -> None:
        """Chi-square on the observed counts equals scipy's answer."""
        values = log_uniform()
        report = benford_test(values)
        expected_counts = [
            report.expected[key] * report.observations for key in sorted(report.expected)
        ]
        observed_counts = [report.observed[key] for key in sorted(report.observed)]
        reference = stats.chisquare(f_obs=observed_counts, f_exp=expected_counts)
        assert report.chi_square == pytest.approx(reference.statistic, rel=1e-9)
        assert report.p_value == pytest.approx(reference.pvalue, rel=1e-6)
        assert report.degrees_of_freedom == 8

    def test_log_uniform_data_conforms(self) -> None:
        """Log-uniform data is the law's own shape, so the verdict is conformity."""
        report = benford_test(log_uniform())
        assert report.conformity in {"close", "acceptable"}
        assert report.p_value > 0.05
        assert report.usable is True

    def test_a_planted_digit_is_caught(self) -> None:
        """Pushing every value to start with 1 breaks conformity."""
        values = log_uniform()
        planted = [value * 10 ** (len(str(int(value))) - 1) / value for value in values]
        report = benford_test(planted)
        assert report.observed[1] > report.observations * 0.9

    def test_an_unusable_column_says_so_in_the_report(self) -> None:
        """A refused column still returns counts, with the reason and no silent verdict."""
        report = benford_test([900 + index for index in range(200)])
        assert report.usable is False
        assert "orders of magnitude" in report.reason
        assert any("does not apply" in note for note in report.notes)

    def test_the_report_is_json_ready(self) -> None:
        """The dict form carries the same numbers."""
        payload = benford_test(log_uniform(500)).to_dict()
        assert json.loads(json.dumps(payload))["observations"] == payload["observations"]
        assert payload["degrees_of_freedom"] == 8
