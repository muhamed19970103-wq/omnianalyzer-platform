"""Column type inference: the kind and the confidence it reports."""

from __future__ import annotations

from decimal import Decimal

from omni.ingest.infer import ColumnKind, infer_column
from omni.ingest.locale import detect_locale, parse_number


def test_eastern_arabic_numerals_are_read_as_integers_with_confidence() -> None:
    """Arabic-Indic digits are numbers, and five rows are evidence but not proof."""
    profile = infer_column("amount", ["١٢٣٤", "٥٦٧٨", "٩٠١٢", "٣٤٥٦", "٧٨٩٠"])
    assert profile.kind is ColumnKind.INTEGER
    assert profile.matched == 5
    assert 0.7 <= profile.confidence < 0.9
    larger = infer_column("amount", [str(index) for index in range(200)])
    assert larger.kind is ColumnKind.INTEGER
    assert larger.confidence > 0.95


def test_a_column_of_words_is_not_called_numeric() -> None:
    """A text column keeps its kind."""
    profile = infer_column("city", ["القاهرة", "الجيزة", "الإسكندرية"])
    assert profile.kind is ColumnKind.TEXT


def test_european_amounts_are_read_with_their_own_separators() -> None:
    """1.234,56 is one thousand two hundred, not one point two three four."""
    profile = infer_column("amount", ["1.234,56", "2.000,00", "980,25", "12.345,67"])
    assert profile.kind is ColumnKind.DECIMAL
    assert profile.locale == "eu"


def test_arabic_separator_amounts_are_read_as_numbers() -> None:
    """Amounts written with the Arabic separators are numbers, not text."""
    profile = infer_column("amount", ["١٢٣٤٫٥٦", "٢٠٠٠٫٠٠", "٩٨٠٫٢٥"])
    assert profile.kind is ColumnKind.DECIMAL
    assert profile.matched == 3


def test_the_arabic_separators_are_folded_before_the_locale_is_applied() -> None:
    """The Arabic decimal and thousands separators read as . and ,."""
    english = detect_locale(["1", "2"])[0]
    assert parse_number("١٢٣٤٫٥٦", english) == Decimal("1234.56")
    assert parse_number("١٢٣٤٬٥٦٧٫٨٩", english) == Decimal("1234567.89")
    assert parse_number("١٢٣٤٬٥٦٧", english) == Decimal("1234567")


def test_a_value_whose_separators_contradict_the_locale_is_refused() -> None:
    """1.234,56 under en_US is refused, not read as 1.23456."""
    english = detect_locale(["1", "2"])[0]
    assert parse_number("1.234,56", english) is None
    assert parse_number("1,234.56", english) == Decimal("1234.56")
    european = detect_locale(["1.234,50", "2.000,00"])[0]
    assert parse_number("1.234,56", european) == Decimal("1234.56")
    assert parse_number("1,234.56", european) is None
