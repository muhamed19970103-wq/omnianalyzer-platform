"""Rounding-law tests: the rounding part and the real part stay separate."""

from __future__ import annotations

from decimal import Decimal

import pytest

from omni.fiscal.recompute import MATCH, REAL_DIFFERENCE, ROUNDING_ONLY, recompute_tax


class TestKnownAnswers:
    """Recomputations with answers that can be checked by hand."""

    def test_clean_fourteen_percent(self) -> None:
        """1,000 at 14% is exactly 140.00 and the recorded 140.00 matches."""
        result = recompute_tax("1000.00", "0.14", "140.00")
        assert result.exact == Decimal("140.00")
        assert result.rounded == Decimal("140.00")
        assert result.total_difference == Decimal("0.00")
        assert result.verdict == MATCH

    def test_rounding_is_explained_not_hidden(self) -> None:
        """123.45 at 14% is 17.283; the filer wrote 17.283, the rounded figure is 17.28."""
        result = recompute_tax("123.45", "0.14", "17.283")
        assert result.exact == Decimal("17.2830")
        assert result.rounded == Decimal("17.28")
        assert result.rounding_part == Decimal("-0.0030")
        assert result.real_part == Decimal("0.003")
        assert result.verdict == ROUNDING_ONLY

    def test_real_difference_is_named(self) -> None:
        """A recorded 130.00 against a rounded 140.00 is a real difference of -10.00."""
        result = recompute_tax("1000.00", "0.14", "130.00")
        assert result.real_part == Decimal("-10.00")
        assert result.verdict == REAL_DIFFERENCE
        assert result.rounding_part == Decimal("0.00")

    def test_one_piastre_is_real_when_tolerance_is_zero(self) -> None:
        """Without a declared tolerance, a piastre is a real difference."""
        result = recompute_tax("1000.00", "0.14", "140.01")
        assert result.verdict == REAL_DIFFERENCE
        assert result.real_part == Decimal("0.01")

    def test_one_piastre_is_tolerated_when_declared(self) -> None:
        """With a declared 0.01 tolerance the same piastre is inside it."""
        result = recompute_tax("1000.00", "0.14", "140.01", tolerance="0.01")
        assert result.verdict == "فرق تقريب داخل السماحية"
        assert result.real_part == Decimal("0.01")


class TestLaws:
    """The law changes the rounded figure, and the report says which law ran."""

    def test_half_up_versus_half_even(self) -> None:
        """2.675 at 1% is 0.02675; half_up gives 0.03 and half_even 0.03 too here."""
        half_up = recompute_tax("2.675", "0.01", "0.03", law="half_up")
        assert half_up.rounded == Decimal("0.03")
        assert half_up.law == "half_up"

    def test_the_half_point_differs(self) -> None:
        """0.125 rounds to 0.13 under half_up and 0.12 under half_even."""
        assert recompute_tax("0.125", "1", "0.13", law="half_up").rounded == Decimal("0.13")
        assert recompute_tax("0.125", "1", "0.12", law="half_even").rounded == Decimal("0.12")

    def test_zero_places(self) -> None:
        """Tax rounded to whole pounds is declared with places=0."""
        result = recompute_tax("1000.00", "0.14", "140", places=0)
        assert result.rounded == Decimal("140")
        assert result.verdict == MATCH


class TestRefusals:
    """Bad inputs are refused, not coerced."""

    def test_rate_above_one_is_refused(self) -> None:
        """A rate of 14 instead of 0.14 is a unit error."""
        with pytest.raises(ValueError, match="outside 0 to 1"):
            recompute_tax("100", "14", "14")

    def test_negative_tolerance_is_refused(self) -> None:
        """A negative tolerance would silently widen nothing."""
        with pytest.raises(ValueError, match="cannot be negative"):
            recompute_tax("100", "0.14", "14", tolerance="-1")

    def test_float_is_refused(self) -> None:
        """A float amount is refused, as everywhere in this package."""
        with pytest.raises(Exception, match="float"):
            recompute_tax(1000.0, "0.14", "140.00")
