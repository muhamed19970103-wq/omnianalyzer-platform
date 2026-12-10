"""Arabic text normalization: hamza, taa marbuta, diacritics, digits, punctuation."""

from __future__ import annotations

import pytest

from omni.normalization.text import (
    folded_letters,
    has_arabic,
    has_diacritics,
    normalize_arabic_text,
    text_key,
)
from omni.rules.normalize import LETTER_TABLE, fold

#: Pairs that must produce one matching key: the same word as people write it.
VARIANT_PAIRS = [
    ("أحمد", "احمد"),
    ("إبراهيم", "ابراهيم"),
    ("آمنة", "امنة"),
    ("مصطفى", "مصطفي"),
    ("فاطمة", "فاطمه"),
    ("مُحَمَّد", "محمد"),
    ("محمـــد", "محمد"),
    ("مؤمن", "مومن"),
    ("مسؤول", "مسوول"),
    ("عبدُ الله", "عبد الله"),
    ("شَرِكَة النِيل", "شركه النيل"),
    ("ﻻ", "لا"),
    ("ﻷ", "لا"),
    ("١٢٣٤٥٦٧٨٩٠", "1234567890"),
    ("۰۱۲۳۴۵", "012345"),
]


class TestArabicVariants:
    """The letter forms that spell the same word: alef, taa marbuta, alef maqsura, diacritics."""

    @pytest.mark.parametrize(("written", "plain"), VARIANT_PAIRS)
    def test_variants_fold_to_one_key(self, written: str, plain: str) -> None:
        """Every spelling of the same word reaches one key."""
        assert text_key(written) == text_key(plain)

    def test_hamza_forms_are_one_alef(self) -> None:
        """أ إ آ ٱ all fold to the bare alef in the key."""
        for form in ("أحمد", "إحمد", "آحمد", "ٱحمد"):
            assert text_key(form) == "احمد"

    def test_taa_marbuta_folds_to_haa(self) -> None:
        """فاطمة and فاطمه are one key."""
        assert text_key("فاطمة") == "فاطمه"

    def test_alef_maqsura_folds_to_yaa(self) -> None:
        """مصطفى and مصطفي are one key."""
        assert text_key("مصطفى") == "مصطفي"

    def test_hamza_carriers_fold_to_their_seat(self) -> None:
        """ئ folds to ي and ؤ folds to و."""
        assert text_key("مسؤول") == "مسوول"
        assert text_key("مؤمن") == "مومن"

    def test_persian_letters_fold_to_arabic(self) -> None:
        """The Persian keyboard writes the same letters with another code point."""
        assert text_key("کریم") == text_key("كريم")

    def test_diacritics_are_removed(self) -> None:
        """Tashkeel never survives into the key."""
        assert text_key("مُحَمَّد") == "محمد"

    def test_tatweel_and_invisible_marks_are_removed(self) -> None:
        """Kashida and the bidi marks do not survive either."""
        assert text_key("محـ\u200cمد\u200f") == "محمد"

    def test_arabic_punctuation_and_percent_become_latin(self) -> None:
        """Each Arabic punctuation mark has one Latin counterpart."""
        assert text_key("١٢٪") == "12%"
        assert text_key("أ، ب؛ ج؟") == "ا, ب; ج?"  # noqa: RUF001 - the Arabic characters are the input under test
        assert text_key("١٢٫٥") == "12.5"  # noqa: RUF001 - the Arabic characters are the input under test
        assert text_key("١٬٢٣٤") == "1,234"  # noqa: RUF001 - the Arabic characters are the input under test

    def test_whitespace_is_collapsed(self) -> None:
        """Repeated and trailing spaces carry no meaning."""
        assert text_key("محمد   علي ") == "محمد علي"


class TestTheKeyMatchesTheRulesEngine:
    """The key must equal what the rules engine's own fold() produces, letter for letter."""

    def test_the_key_uses_every_letter_the_rules_engine_folds(self) -> None:
        """The two tables are one table: a letter folded by one is folded by the other."""
        engine = {chr(code) for code in LETTER_TABLE}
        assert folded_letters() == engine

    @pytest.mark.parametrize(
        "value",
        [
            "أحمد",
            "مُحَمَّد",
            "ﻻ",
            "١٢٣",
            "١٢٪",
            "کریم",
            "عبدُ الله",
            "شَرِكَة النِيل",
            "Ahmed Ali",
            "",
        ],
    )
    def test_the_key_equals_the_engine_fold(self, value: str) -> None:
        """Two keys for one value would be two different answers to one question."""
        assert text_key(value) == fold(value)


class TestTheDisplayForm:
    """The display form keeps the writing a reader sees and only unifies what has one shape."""

    def test_display_keeps_the_letters_as_written(self) -> None:
        """The key is for matching; the display value is what the user recognises."""
        reading = normalize_arabic_text("أحمد", mode="display")
        assert reading.display == "أحمد"
        assert reading.result == "أحمد"

    def test_display_still_removes_what_is_not_readable(self) -> None:
        """Diacritics, kashida and bidi marks are not readable content."""
        reading = normalize_arabic_text("مُحَمَّد محمـــد\u200f", mode="display")
        assert reading.display == "محمد محمد"

    def test_display_keeps_indic_digits(self) -> None:
        """A display value shows the digits the source wrote."""
        assert normalize_arabic_text("١٢٣", mode="display").display == "١٢٣"

    def test_the_reading_carries_both_forms(self) -> None:
        """One call gives the caller the value to show and the key to match."""
        reading = normalize_arabic_text("أحمد")
        assert reading.key == "احمد"
        assert reading.display == "أحمد"


class TestHelpers:
    """has_arabic, has_diacritics and folded_letters."""

    def test_diacritics_are_detected(self) -> None:
        """A value with tashkeel can be reported as such."""
        assert has_diacritics("مُحَمَّد")
        assert not has_diacritics("محمد")

    def test_arabic_is_detected_for_layout(self) -> None:
        """RTL layout depends on whether the value holds an Arabic letter."""
        assert has_arabic("محمد")
        assert not has_arabic("Ahmed")

    def test_a_non_text_value_is_refused(self) -> None:
        """Normalizing a number as text is a caller bug, not a value to fold."""
        with pytest.raises(TypeError):
            normalize_arabic_text(123)  # type: ignore[arg-type]
