"""Reading written numbers: separators, negatives, percent, currency, digits."""

from __future__ import annotations

from decimal import Decimal

import pytest

from omni.normalization.numbers import parse_decimal, read_number


class TestSeparators:
    """Group marks, decimal marks, and the ambiguous three-digit tail."""

    @pytest.mark.parametrize(
        ("written", "expected"),
        [
            ("1,234.56", "1234.56"),
            ("1.234,56", "1234.56"),
            ("1234.56", "1234.56"),
            ("1234", "1234"),
            ("1 234,56", "1234.56"),
            ("1\u00a0234.56", "1234.56"),
        ],
    )
    def test_thousands_and_decimal_separators(self, written: str, expected: str) -> None:
        """The separator that appears last is the decimal one."""
        assert read_number(written).value == Decimal(expected)

    def test_arabic_decimal_and_thousands_separators(self) -> None:
        """The Arabic decimal mark and the Arabic thousands mark are both read."""
        assert read_number("١٬٢٣٤٫٥٦").value == Decimal("1234.56")  # noqa: RUF001 - the Arabic characters are the input under test

    def test_a_single_comma_with_two_digits_is_a_decimal(self) -> None:
        """12,5 is twelve and a half in the European notation."""
        assert read_number("12,5").value == Decimal("12.5")

    def test_three_digit_groups_are_thousands(self) -> None:
        """1.234.567 is one million two hundred thousand and more."""
        assert read_number("1.234.567").value == Decimal("1234567")


class TestNegatives:
    """Parentheses, a trailing minus, and the Unicode minus signs."""

    def test_parentheses_mean_negative(self) -> None:
        """Accounting writes a negative between parentheses."""
        assert read_number("(1,234.56)").value == Decimal("-1234.56")

    def test_arabic_parentheses_are_read_the_same(self) -> None:
        """Arabic typography uses its own parentheses and means the same."""
        assert read_number("(١٬٢٣٤٫٥٦)").value == Decimal("-1234.56")  # noqa: RUF001 - the Arabic characters are the input under test

    def test_a_trailing_minus_means_negative(self) -> None:
        """Some payroll and bank exports put the sign after the amount."""
        assert read_number("1,234.56-").value == Decimal("-1234.56")

    def test_the_unicode_minus_is_a_minus(self) -> None:
        """U+2212 is what a typesetter uses; it is still a minus."""
        assert read_number("\u22121234.56").value == Decimal("-1234.56")


class TestPercent:
    """A percent sign makes the reading a percent and checks it against a hundred."""

    def test_percent_is_flagged_and_not_divided(self) -> None:
        """A normalization does not decide the arithmetic: 14 stays 14."""
        reading = read_number("14٪")
        assert reading.value == Decimal("14")
        assert reading.percent

    def test_the_fraction_is_available_explicitly(self) -> None:
        """The caller that wants 0.14 asks for it, and it is exact."""
        assert read_number("14%").as_fraction() == Decimal("0.14")

    def test_a_percent_above_one_hundred_is_reported(self) -> None:
        """A rate of 140% is a caveat the report has to carry."""
        assert read_number("140%").note_code == "OMNI-NRM-016"

    def test_a_number_without_a_percent_is_not_a_fraction(self) -> None:
        """14 is not 0.14 unless the document wrote a percent sign."""
        assert read_number("14").as_fraction() is None


class TestCurrency:
    """A currency token beside a number is lifted out of the digits and named."""

    def test_the_currency_written_beside_the_amount_is_extracted(self) -> None:
        """An amount carries its currency with it."""
        assert read_number("1,234.56 ج.م").currency == "EGP"
        assert read_number("1,234.56 USD").currency == "USD"

    def test_the_currency_does_not_stop_the_number_being_read(self) -> None:
        """The token is stripped and the amount is read."""
        assert read_number("1,234.56 ج.م").value == Decimal("1234.56")


class TestAmbiguity:
    """1.234 keeps the value it most likely has and reports the other reading."""

    def test_one_dot_and_three_digits_returns_both_readings(self) -> None:
        """1.234 is one thousand two hundred and thirty four, or one and a bit."""
        reading = read_number("1.234")
        assert reading.value == Decimal("1234")
        assert reading.alternative == Decimal("1.234")
        assert reading.note_code == "OMNI-NRM-018"

    def test_a_declared_hint_resolves_the_ambiguity(self) -> None:
        """The file's notation is a declaration, and it wins."""
        reading = read_number("1.234", decimal_hint=".")
        assert reading.value == Decimal("1.234")
        assert reading.alternative is None
        assert reading.note_code is None

    def test_the_hint_is_honoured_for_the_european_notation(self) -> None:
        """1.234,56 read with a comma hint is a thousand and a bit."""
        assert parse_decimal("1.234,56", decimal_hint=",") == Decimal("1234.56")


class TestRefusals:
    """Text that is not a number comes back empty with a code, never as a guess."""

    def test_text_without_a_number_is_refused_with_a_code(self) -> None:
        """A plausible number would be an invented one."""
        reading = read_number("غير متاح")
        assert reading.value is None
        assert reading.code == "OMNI-NRM-010"
        assert reading.reason_ar

    def test_an_empty_value_has_its_own_code(self) -> None:
        """An empty cell is not a misread cell."""
        assert read_number("").code == "OMNI-NRM-015"

    def test_the_refusal_explains_itself_in_arabic(self) -> None:
        """The user reads the reason, not a code."""
        assert "غير مقروء" in read_number("غير متاح").explain_ar()

    def test_a_read_value_explains_the_rules_that_shaped_it(self) -> None:
        """The explanation names the separators rule that changed the text."""
        assert "N-NUM-01" in read_number("1,234.56").explain_ar()
