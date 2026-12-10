"""Reading written numbers: separators, negatives, percent, currency, digits."""

from __future__ import annotations

from decimal import Decimal

import pytest

from omni.normalization.numbers import parse_decimal, read_number
from omni.normalization.pipeline import FieldPolicy, mixed_percent_note, normalize_field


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
        assert read_number("١٬٢٣٤٫٥٦").value == Decimal("1234.56")

    def test_a_single_comma_with_two_digits_is_a_decimal(self) -> None:
        """12,5 is twelve and a half in the European notation."""
        assert read_number("12,5").value == Decimal("12.5")

    def test_three_digit_groups_are_thousands(self) -> None:
        """1.234.567 is one million two hundred thousand and more."""
        assert read_number("1.234.567").value == Decimal("1234567")


class TestInvisibleMarks:
    """A direction mark is not part of the number and must not hide it."""

    @pytest.mark.parametrize(
        "mark",
        [
            "\u061c",  # ARABIC LETTER MARK
            "\u200e",  # LEFT-TO-RIGHT MARK
            "\u200f",  # RIGHT-TO-LEFT MARK
            "\u202b",  # RIGHT-TO-LEFT EMBEDDING
            "\u2067",  # RIGHT-TO-LEFT ISOLATE
        ],
        ids=["alm", "lrm", "rlm", "rle", "rli"],
    )
    def test_a_direction_mark_does_not_hide_a_number(self, mark: str) -> None:
        """The same amount with a mark on either side reads the same either way."""
        assert read_number(f"{mark}12,345.67{mark}").value == Decimal("12345.67")
        assert read_number(f"{mark}١٢٬٣٤٥٫٦٧{mark}").value == Decimal("12345.67")


class TestNegatives:
    """Parentheses, a trailing minus, and the Unicode minus signs."""

    def test_parentheses_mean_negative(self) -> None:
        """Accounting writes a negative between parentheses."""
        assert read_number("(1,234.56)").value == Decimal("-1234.56")

    def test_arabic_parentheses_are_read_the_same(self) -> None:
        """Arabic typography uses its own parentheses and means the same."""
        assert read_number("(١٬٢٣٤٫٥٦)").value == Decimal("-1234.56")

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


class TestNV01:
    """NV-01: a three-digit tail that cannot be a thousands group was one anyway.

    Measured on ``022c128``: ``read_number("1234.567").value`` was ``1234567`` and
    ``read_number("0.125").value`` was ``125``, both with no caveat at all. The
    three-digit tail rule treated every mark as a thousands mark without asking
    whether what stood before it could be a thousands group: a four-digit integer
    part cannot be one, and no one writes ``0.125`` for a hundred and twenty five.
    On a Kuwaiti or Bahraini amount (three decimal places) that is a thousandfold
    money error, silently.
    """

    @pytest.mark.parametrize(
        ("written", "expected"),
        [
            ("1234.567", "1234.567"),
            ("0.125", "0.125"),
            ("1234,567", "1234.567"),
            ("0,125", "0.125"),
        ],
    )
    def test_nv01_a_three_digit_tail_that_cannot_be_a_group_is_decimal(
        self, written: str, expected: str
    ) -> None:
        """NV-01: the value, not a caveat, has to be the one that was written."""
        assert read_number(written).value == Decimal(expected)

    @pytest.mark.parametrize(("written", "expected"), [("1.234", "1234"), ("12,345", "12345")])
    def test_nv01_a_real_thousands_group_still_reads_as_thousands(
        self, written: str, expected: str
    ) -> None:
        """NV-01: the value, not a caveat, has to be the one that was written."""
        assert read_number(written).value == Decimal(expected)


class TestNV02:
    """NV-02: the ambiguity caveat covered the dot only, and named no values.

    Measured on ``022c128``: ``read_number("1.234")`` carried ``OMNI-NRM-018`` but
    ``read_number("1,234")`` carried nothing, although both read two ways, and the
    sentence never said which two numbers were meant. A caveat the user has to do
    arithmetic to understand is not a caveat.
    """

    @pytest.mark.parametrize("written", ["1.234", "1,234"])
    def test_nv02_both_shapes_of_the_ambiguous_number_carry_the_caveat(self, written: str) -> None:
        """NV-02: one mark and three digits after it is ambiguous whichever mark it is."""
        reading = read_number(written)
        assert reading.note_code == "OMNI-NRM-018"
        assert reading.alternative == Decimal("1.234")
        assert "1234" in reading.note_ar
        assert "1.234" in reading.note_ar

    @pytest.mark.parametrize(
        "written", ["12,345", "12.345", "123,456", "1,234.56", "1.234,56", "1234"]
    )
    def test_nv02_a_decisive_number_carries_no_caveat(self, written: str) -> None:
        """NV-02: the caveat is a signal, so a number that reads one way stays silent."""
        assert read_number(written).note_code is None

    @pytest.mark.parametrize(("written", "hint"), [("1,234", "."), ("1.234", ",")])
    def test_nv02_a_declared_decimal_mark_settles_it_silently(
        self, written: str, hint: str
    ) -> None:
        """NV-02: the project's own decimal mark removes the doubt and the sentence."""
        reading = read_number(written, decimal_hint=hint)
        assert reading.value == Decimal("1234")
        assert reading.note_code is None
        assert reading.alternative is None


class TestNV03:
    """NV-03: a Gulf or Levant currency word was not a currency at all.

    Measured on ``022c128``: ``read_number("1.234 د.ك")`` returned no value at all,
    and ``د.إ`` could never resolve because the lookup folded it to ``د.ا`` first,
    the same form ``د.أ`` folds to. A tool sold in Egypt and the Gulf that does not
    know the Kuwaiti dinar is not finished.
    """

    @pytest.mark.parametrize(
        ("written", "code"),
        [
            ("د.ك", "KWD"),
            ("KD", "KWD"),
            ("د.ب", "BHD"),
            ("د.أ", "JOD"),
            ("د.إ", "AED"),
            ("ر.ق", "QAR"),
            ("ر.ع", "OMR"),
            ("ر.ي", "YER"),
            ("د.ت", "TND"),
            ("د.ج", "DZD"),
            ("د.م", "MAD"),
            ("د.ل", "LYD"),
            ("ل.س", "SYP"),
            ("دينار كويتي", "KWD"),
        ],
    )
    def test_nv03_the_region_currencies_are_read(self, written: str, code: str) -> None:
        """NV-03: every currency of the region resolves to its ISO code."""
        assert read_number(f"1.234 {written}").currency == code


class TestNV06:
    """NV-06: the pipeline read the percent and then threw it away.

    Measured on ``022c128``: ``read_rate("12%")`` was right (12, percent, 0.12) and
    ``read_rate("12.5")`` was right (12.5, no percent), but ``normalize_field``
    called ``read_number`` and ``NormalizedField`` had no ``percent`` and no
    ``as_fraction``, so a column mixing the two came out as 12 and 12.5 with
    nothing said. Every total taken from that column is meaningless.
    """

    def test_nv06_the_percent_survives_the_pipeline(self) -> None:
        """NV-06: the field keeps both the written number and its fraction of one."""
        policy = FieldPolicy(kind="number")
        percent = normalize_field("rate", "12%", policy)
        plain = normalize_field("rate", "12.5", policy)
        assert (percent.value, percent.percent, percent.as_fraction) == (12, True, Decimal("0.12"))
        assert (plain.value, plain.percent, plain.as_fraction) == (Decimal("12.5"), False, None)

    def test_nv06_a_column_mixing_percents_and_numbers_carries_one_note(self) -> None:
        """NV-06: one note for the column, saying what its total already is."""
        policy = FieldPolicy(kind="number")
        fields = [
            normalize_field("rate", "12%", policy),
            normalize_field("rate", "12.5", policy),
            normalize_field("rate", "8%", policy),
        ]
        note = mixed_percent_note(fields)
        assert note is not None
        code, message = note
        assert code == "OMNI-NRM-023"
        assert "مش معناه حاجة" in message
        assert "12%" in message
        assert "12.5" in message

    @pytest.mark.parametrize("values", [["12%", "8%", "3,5%"], ["12.5", "8", "3.5"], ["12%", "نص"]])
    def test_nv06_a_column_of_one_shape_carries_no_note(self, values: list[str]) -> None:
        """NV-06: the note is a signal, so a clean column stays silent."""
        policy = FieldPolicy(kind="number")
        fields = [normalize_field("rate", value, policy) for value in values]
        assert mixed_percent_note(fields) is None
