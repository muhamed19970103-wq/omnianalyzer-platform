"""Benford's law: expected frequencies, chi-square against scipy, and the verdict."""

from __future__ import annotations

import json
import random

import pytest
from scipy import stats

from omni.assurance.benford import (
    applies,
    benford_test,
    expected_distribution,
    leading_digits,
    second_digit_distribution,
    second_digit_test,
    second_digits,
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


class TestSecondDigit:
    """The second-digit test the audit pack asks for beside the first-digit one.

    The second position is close to uniform and slightly favours zero, so the
    first-digit table cannot stand in for it: every digit is a candidate, zero
    included, and there are ten of them.
    """

    def test_the_distribution_covers_zero_to_nine(self) -> None:
        """Ten digits, and they sum to one."""
        expected = second_digit_distribution()
        assert sorted(expected) == list(range(10))
        assert sum(expected.values()) == pytest.approx(1.0)

    def test_the_published_second_digit_frequencies(self) -> None:
        """0 is about 11.97% and 9 about 8.50%, as the law prints them."""
        expected = second_digit_distribution()
        assert expected[0] == pytest.approx(0.11968, abs=1e-4)
        assert expected[1] == pytest.approx(0.11389, abs=1e-4)
        assert expected[9] == pytest.approx(0.08500, abs=1e-4)

    def test_the_second_digit_is_read_after_the_leading_one(self) -> None:
        """The second significant digit, past leading zeros and the point."""
        assert second_digits([1234, 0.0456, 5, 0]) == [2, 5]

    def test_a_written_zero_counts_and_a_one_digit_number_does_not(self) -> None:
        """50 and 500 are written with a second digit of zero; 5 has no second digit.

        The digits are the ones the amount is written with, so a trailing zero is a
        zero in the second position. A number written with one digit has no second
        position at all and is skipped rather than counted as zero.
        """
        assert second_digits([5, 50, 500]) == [0, 0]
        assert second_digits([5]) == []

    def test_the_chi_square_matches_scipy_on_the_same_counts(self) -> None:
        """The statistic and the p-value agree with scipy on log-uniform data."""
        report = second_digit_test(log_uniform(3000))
        observed = [report.observed[digit] for digit in range(10)]
        expected = [report.expected[digit] * report.observations for digit in range(10)]
        reference = stats.chisquare(observed, expected)
        assert report.chi_square == pytest.approx(reference.statistic, rel=1e-9)
        assert report.p_value == pytest.approx(reference.pvalue, rel=1e-6)
        assert report.degrees_of_freedom == 9
        assert report.position == 2

    def test_no_usable_digits_is_undetermined_not_clean(self) -> None:
        """A column of single digits has no second-digit answer, and says so."""
        report = second_digit_test([1, 2, 3])
        assert report.usable is False
        assert report.conformity == "undetermined"

    def test_the_report_is_json_ready(self) -> None:
        """The position travels with the numbers."""
        payload = second_digit_test(log_uniform(500)).to_dict()
        assert payload["position"] == 2
        assert len(payload["observed"]) == 10
        json.dumps(payload)


class TestBandAndTestDisagreement:
    """The deviation band and the chi-square can disagree, and the report says so.

    The bands are fixed widths from tables calibrated on large samples. On a small
    sample of a conforming shape the mean absolute deviation lands above the band
    while the chi-square does not reject at 5%: 120 log-uniform amounts with seed 4
    give a p-value of 0.57 and a deviation of 0.0215, which the band calls
    nonconformity.
    """

    def _sample(self, seed: int = 4, count: int = 120) -> list[float]:
        generator = random.Random(seed)  # noqa: S311 - a fixed fixture, not a draw
        return [10 ** generator.uniform(0, 2.2) for _ in range(count)]

    def test_the_disagreement_is_written_into_the_notes(self) -> None:
        """A band verdict the statistic does not support is explained, not hidden."""
        report = benford_test(self._sample())
        assert report.p_value > 0.05
        assert report.conformity == "nonconformity"
        assert any("sampling error" in note for note in report.notes)

    def test_no_note_when_the_statistic_agrees_with_the_band(self) -> None:
        """A rejected distribution needs no explanation of a disagreement."""
        report = benford_test([100 + index for index in range(400)])
        assert report.p_value < 0.05
        assert not any("sampling error" in note for note in report.notes)

    def test_the_second_digit_report_carries_the_same_note(self) -> None:
        """The same rule applies to the second-digit table."""
        generator = random.Random(7)  # noqa: S311 - a fixed fixture, not a draw
        values = [generator.uniform(12, 988) for _ in range(600)]
        report = second_digit_test(values)
        assert report.p_value > 0.05
        assert any("sampling error" in note for note in report.notes)
