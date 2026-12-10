"""Sequence tests: gaps, ranges, duplicates and order."""

from __future__ import annotations

import pytest

from omni.assurance.sequence import analyse_sequence, parse_numbers


class TestParsing:
    """Numbers are read out of prefixed values."""

    def test_a_prefix_is_ignored(self) -> None:
        """INV-000123 is the number 123."""
        numbers, unparsed = parse_numbers(["INV-000123", "INV-000124"])
        assert numbers == [123, 124]
        assert unparsed == ()

    def test_float_typed_numbers_are_read_as_the_numbers_they_are(self) -> None:
        """A voucher column with one blank cell arrives as floats, not integers.

        ``str(123.0)`` ends in a digit, so the trailing-number rule read the ".0"
        as the number zero: a series of 1, 2, 3, 4 became four zeros and was
        reported as four duplicates of 0 with every number missing.
        """
        numbers, unparsed = parse_numbers([1.0, 2.0, 3.0, 4.0])
        assert numbers == [1, 2, 3, 4]
        assert unparsed == ()
        assert analyse_sequence([1.0, 2.0, 3.0, 4.0]).complete is True

    def test_a_whole_number_written_with_a_point_is_read_whole(self) -> None:
        """A CSV cell of "123.00" is voucher 123, not voucher 0."""
        numbers, _ = parse_numbers(["123.00", "124.00"])
        assert numbers == [123, 124]

    def test_a_fractional_value_has_no_voucher_number(self) -> None:
        """Half a document number is not a document number."""
        numbers, unparsed = parse_numbers([1.5])
        assert numbers == []
        assert unparsed == ("1.5",)

    def test_text_without_a_number_is_kept_as_unparsed(self) -> None:
        """A value with no digits is reported, not silently dropped."""
        numbers, unparsed = parse_numbers(["INV-1", "بدون رقم"])
        assert numbers == [1]
        assert unparsed == ("بدون رقم",)


class TestSequence:
    """The report names what is missing and what repeats."""

    def test_gaps_are_listed_and_long_runs_become_ranges(self) -> None:
        """A single missing number is listed alone; three in a row become a range."""
        report = analyse_sequence([1, 2, 3, 5, 6, 10])
        assert report.missing == (4, 7, 8, 9)
        assert report.missing_ranges == ((7, 9),)
        assert report.expected_count == 10
        assert report.complete is False

    def test_a_duplicate_is_named_with_its_count(self) -> None:
        """The repeated number and how often it repeats."""
        report = analyse_sequence([1, 2, 2, 3])
        assert report.duplicates == {2: 2}

    def test_order_breaks_are_counted(self) -> None:
        """A number smaller than the one before it is one break."""
        report = analyse_sequence([1, 2, 5, 4, 6])
        assert report.out_of_order == 1

    def test_a_complete_series_is_complete(self) -> None:
        """One of each number in order is the clean case."""
        report = analyse_sequence([1, 2, 3, 4])
        assert report.complete is True
        assert report.missing == ()
        assert report.duplicates == {}

    def test_a_step_of_two_is_respected(self) -> None:
        """Even voucher numbers only: nothing odd is missing."""
        report = analyse_sequence([2, 4, 6, 10], step=2)
        assert report.missing == (8,)

    def test_an_empty_series_returns_zeros(self) -> None:
        """No numbers is not a crash."""
        report = analyse_sequence([])
        assert report.present == 0
        assert report.to_dict()["complete"] is False

    def test_a_bad_step_is_refused(self) -> None:
        """A step below one is meaningless."""
        with pytest.raises(ValueError, match="at least one"):
            analyse_sequence([1, 2], step=0)
