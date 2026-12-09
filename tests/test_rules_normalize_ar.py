"""Arabic normalization suite: letters, diacritics, digits, names, addresses, dates."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from omni.rules.evaluator import FxRate, FxTable
from omni.rules.normalize import (
    NormalizationError,
    convert_currency,
    digit_readings,
    fold,
    fold_letters,
    has_arabic_indic_digits,
    normalize_address,
    normalize_currency,
    normalize_digits,
    normalize_name,
    parse_date_text,
    strip_diacritics,
)

#: Pairs that must fold to the same key: the same name written the way people write it.
VARIANT_PAIRS = [
    ("أحمد", "احمد"),
    ("إبراهيم", "ابراهيم"),
    ("آمنة", "امنة"),
    ("مصطفى", "مصطفي"),
    ("فاطمة", "فاطمه"),
    ("مُحَمَّد", "محمد"),
    ("عبدُ الله", "عبد الله"),
    ("محمـــد", "محمد"),
    ("شَرِكَة النِيل", "شركه النيل"),
    ("مؤمن", "مومن"),
    ("مسؤول", "مسوول"),
    ("١٢٣", "123"),
    ("١٢٣٤٥٦٧٨٩٠", "1234567890"),
    ("۰۱۲۳۴۵", "012345"),
]


class TestLetterVariants:
    @pytest.mark.parametrize(("written", "plain"), VARIANT_PAIRS)
    def test_variants_fold_together(self, written: str, plain: str) -> None:
        """Every spelling variant folds to the same matching key."""
        assert fold(written) == fold(plain)

    def test_diacritics_are_removed(self) -> None:
        """Diacritics disappear from the key."""
        assert strip_diacritics("مُحَمَّد") == "محمد"

    def test_tatweel_and_invisible_marks_are_removed(self) -> None:
        """Tatweel, zero-width joiners and bidi marks do not survive folding."""
        assert fold("محـ\u200cمد\u200f") == "محمد"

    def test_letters_keep_their_identity_outside_the_table(self) -> None:
        """Folding only touches the variants in the table."""
        assert fold_letters("كتب") == "كتب"


class TestDigits:
    def test_arabic_indic_digits_are_detected_and_mapped(self) -> None:
        """Arabic-Indic digits are recognised and become ASCII digits."""
        assert has_arabic_indic_digits("فاتورة ١٢٣")
        assert normalize_digits("١٢٣٤٥") == "12345"
        assert normalize_digits("۱۲۳") == "123"

    def test_both_readings_are_returned(self) -> None:
        """A number gets a direct reading and a reversed reading."""
        direct, reversed_reading = digit_readings("١٢.٥٠")
        assert direct == Decimal("12.50")
        assert reversed_reading == Decimal("5.21")

    def test_a_non_numeric_run_has_no_reading(self) -> None:
        """Text has no numeric reading at all."""
        assert digit_readings("فاتورة") == (None, None)


class TestNames:
    def test_honorific_is_split_off(self) -> None:
        """A leading honorific is recorded separately from the name."""
        name = normalize_name("المهندس أحمد  محمد")
        assert name.honorific == "المهندس"
        assert name.display == "أحمد محمد"
        assert name.key == "احمد محمد"

    def test_a_name_without_honorific_is_unchanged(self) -> None:
        """A plain name keeps its display form."""
        assert normalize_name("شركة النيل").display == "شركة النيل"


class TestAddresses:
    def test_abbreviation_and_digits(self) -> None:
        """Street abbreviations expand and Arabic-Indic digits become ASCII."""
        address = normalize_address("ش. الجيزة رقم ١٥")
        assert address.key == "شارع الجيزه رقم 15"
        assert address.building_number == "15"

    def test_missing_building_number_is_none(self) -> None:
        """No number in the text means no number in the result."""
        assert normalize_address("شارع الهرم").building_number is None


class TestDates:
    def test_iso_and_arabic_named_month(self) -> None:
        """ISO dates and Arabic month names both parse."""
        assert parse_date_text("2026-01-02").value == date(2026, 1, 2)
        assert parse_date_text("٢ يناير ٢٠٢٦").value == date(2026, 1, 2)

    def test_day_first_when_the_text_forces_it(self) -> None:
        """25/01 can only be day-first."""
        assert parse_date_text("25/01/2026").value == date(2026, 1, 25)

    def test_ambiguity_is_reported_not_guessed(self) -> None:
        """02/01/2026 has two readings and both are returned."""
        reading = parse_date_text("02/01/2026")
        assert reading.ambiguous
        assert reading.value is None
        assert reading.candidates == (date(2026, 1, 2), date(2026, 2, 1))

    def test_a_caller_can_choose_the_reading(self) -> None:
        """The caller may pin the reading when it knows the source."""
        assert parse_date_text("02/01/2026", day_first=False).value == date(2026, 2, 1)

    def test_text_without_a_date(self) -> None:
        """Text that holds no date returns no date."""
        reading = parse_date_text("بلا تاريخ")
        assert reading.value is None
        assert reading.reason == "no date pattern matched"


class TestCurrencies:
    def test_symbols_and_names_map_to_codes(self) -> None:
        """Arabic and English currency forms map to ISO codes."""
        assert normalize_currency("ج.م") == "EGP"
        assert normalize_currency("جنيه") == "EGP"
        assert normalize_currency("$") == "USD"
        assert normalize_currency("ر.س") == "SAR"
        assert normalize_currency("usd") == "USD"

    def test_an_unknown_currency_is_refused(self) -> None:
        """An unrecognised currency is an error."""
        with pytest.raises(NormalizationError) as error:
            normalize_currency("عملة فضائية")
        assert error.value.code == "OMNI-RULES-021"

    def test_conversion_rounds_to_two_places(self) -> None:
        """Conversion is Decimal arithmetic rounded to piastres."""
        table = FxTable(rates=(FxRate("USD", "EGP", Decimal("50.255"), date(2026, 6, 1)),))
        converted = convert_currency(Decimal("10.00"), "USD", "EGP", table, date(2026, 6, 1))
        assert converted == Decimal("502.55")
