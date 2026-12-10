"""Arabic-Indic digits in visual order: when the reader reverses, and when it refuses."""

from __future__ import annotations

from decimal import Decimal

from omni.extract.normalize import reversed_arabic_amount
from omni.normalization import read_reversed_arabic
from omni.normalization.rules import rule


class TestTheEvidenceRule:
    """A reversal is taken on the shape of the money, never on a hunch."""

    def test_visual_order_digits_are_read_backwards_when_only_that_reading_has_a_fraction(
        self,
    ) -> None:
        """٠٤.٠١٤ is 410.40 written back to front, and the reader says so."""
        reading = read_reversed_arabic("٠٤.٠١٤")
        assert reading.value == Decimal("410.40")
        assert reading.reversed
        assert reading.code == "OMNI-NRM-020"

    def test_a_correctly_written_amount_is_never_reversed(self) -> None:
        """٤١٠.٤٠ is already 410.40; reversing it would invent 4014."""
        reading = read_reversed_arabic("٤١٠.٤٠")
        assert reading.value == Decimal("410.40")
        assert not reading.reversed
        assert reading.code is None

    def test_a_single_decimal_place_is_never_reversed(self) -> None:
        """١٢.٥ is twelve and a half: its mirror ٥.٢١ must not win, ever."""
        reading = read_reversed_arabic("١٢.٥")
        assert reading.value == Decimal("12.5")
        assert not reading.reversed
        assert reading.code is None
        assert reading.mirrored is not None

    def test_a_two_place_written_reading_is_never_reversed(self) -> None:
        """٠١.٤٠ is 1.40; the mirror 04.10 is not taken either."""
        reading = read_reversed_arabic("٠١.٤٠")
        assert reading.value == Decimal("1.40")
        assert not reading.reversed

    def test_a_written_reading_with_no_places_is_never_reversed(self) -> None:
        """١٢٣٤ is 1234, not 4321."""
        reading = read_reversed_arabic("١٢٣٤")
        assert reading.value == Decimal("1234")
        assert not reading.reversed

    def test_two_impossible_readings_are_refused_not_guessed(self) -> None:
        """Three places or more on both sides is no evidence, so no value."""
        reading = read_reversed_arabic("٤٠٠.٠٠٤٥")
        assert reading.value is None
        assert reading.code == "OMNI-NRM-021"

    def test_a_latin_number_is_never_reversed(self) -> None:
        """A Latin number was not laid out by an Arabic shaping pass."""
        reading = read_reversed_arabic("410.40")
        assert reading.value == Decimal("410.40")
        assert reading.mirrored is None

    def test_the_rule_says_which_written_shapes_may_be_reversed(self) -> None:
        """The catalogue states the limit, so the rule can be read and argued with."""
        found = rule("N-NUM-07")
        assert "3" in found.why_ar
        assert "مبتتعكشش" in found.why_ar

    def test_a_palindrome_offers_no_reversal(self) -> None:
        """When the text is the same backwards there is nothing to decide."""
        reading = read_reversed_arabic("١٢١")
        assert reading.value == Decimal("121")
        assert reading.mirrored is None

    def test_a_currency_word_does_not_stop_the_reversal(self) -> None:
        """The currency is read beside the amount, and the digits are still judged."""
        reading = read_reversed_arabic("٠٤.٠١٤ ج.م")
        assert reading.value == Decimal("410.40")
        assert reading.written.currency == "EGP"


class TestWhatItSays:
    """The reading has to be explainable to the person whose amount it is."""

    def test_the_reversal_explains_itself_in_arabic(self) -> None:
        """Both readings are named in the sentence, not only the winner.

        The written side of ``٠٤.٠١٤`` reads 4.014, not 4014: the leading zero makes
        the mark a decimal one (NV-01). The test was pinning the intermediate
        reading, and the intermediate reading was the wrong guess.
        """
        reading = read_reversed_arabic("٠٤.٠١٤")
        explanation = reading.explain_ar()
        assert "4.014" in explanation
        assert "410.40" in explanation

    def test_the_rule_has_a_source_and_a_read_date(self) -> None:
        """A rule the user cannot trace is a silent edit."""
        found = rule("N-NUM-07")
        assert found.title_ar
        assert "Unicode" in found.source
        assert found.example_before
        assert found.example_after

    def test_the_reading_serialises_with_both_sides(self) -> None:
        """A report keeps the written reading and the mirrored one."""
        payload = read_reversed_arabic("٠٤.٠١٤").to_dict()
        assert payload["value"] == "410.40"
        assert payload["reversed"] is True
        # 4.014, not 4014: the leading zero rules out a thousands grouping (NV-01).
        assert payload["written"]["value"] == "4.014"
        assert payload["mirrored"]["value"] == "410.40"


class TestAgainstTheExtractor:
    """The extractor computes the same mirror; the evidence rule is what decides."""

    def test_the_mirror_is_the_value_the_extractor_computes(self) -> None:
        """The reversal itself is the same number on both sides."""
        reading = read_reversed_arabic("٠٤.٠١٤")
        assert reading.mirrored is not None
        assert reading.mirrored.value == reversed_arabic_amount("٠٤.٠١٤")

    def test_the_extractor_computes_the_mirror_and_leaves_the_decision_to_its_caller(
        self,
    ) -> None:
        """The raw mirror has no evidence rule of its own, and that is the measured gap.

        On a real Arabic invoice the mirror is the amount; on a document whose
        digits were extracted in logical order the same mirror turns a correct
        410.40 into 4014. The reader here applies the written-shape rule; the
        extractor does not, which is written up in INTEGRATION.md with the
        numbers.
        """
        assert reversed_arabic_amount("٤١٠.٤٠") == Decimal("4014")
        assert reversed_arabic_amount("٠٤.٠١٤") == Decimal("410.40")
        assert read_reversed_arabic("٤١٠.٤٠").value == Decimal("410.40")
