"""Which way round a line was read, judged by its words."""

from __future__ import annotations

from decimal import Decimal

import pytest

from omni.normalization.orientation import orient_amount, read_orientation
from omni.normalization.rules import rule


class TestTheWordSignal:
    """The words are the evidence, and the share is stated, not implied."""

    def test_a_logical_line_has_no_mirrored_word(self) -> None:
        """A label drawn in reading order is judged logical."""
        reading = read_orientation("الإجمالي:")
        assert reading.verdict == "logical"
        assert reading.mirrored == 0

    def test_a_visual_line_has_its_words_mirrored(self) -> None:
        """The same label drawn in visual order is its own mirror."""
        reading = read_orientation("ﻲﻟﺎﻤﺟﻹﺍ")
        assert reading.verdict == "visual"
        assert reading.mirrored == reading.checked

    def test_presentation_forms_are_folded_before_the_lexicon_is_asked(self) -> None:
        """A PDF hands Arabic back in presentation forms, and they still match."""
        assert read_orientation("اﻹﺟﻤﺎﻟﻲ").verdict == "logical"

    def test_a_split_line_is_not_a_decision(self) -> None:
        """Half the words mirrored is no evidence either way."""
        reading = read_orientation("ةدحولا رعس")
        assert reading.verdict == "unknown"
        assert reading.share == pytest.approx(0.5)

    def test_a_line_of_digits_alone_has_no_word_evidence(self) -> None:
        """Digits say nothing about their own order."""
        reading = read_orientation("٠٤.٠١٤")
        assert reading.verdict == "unknown"
        assert reading.checked == 0


class TestTheAmountUnderTheLine:
    """What the evidence does with an amount once the line is judged."""

    def test_a_logical_line_keeps_the_written_reading(self) -> None:
        """410.40 written correctly stays 410.40 on a logical line.

        The other reading of ``٠٤.٠١٤`` is 4.014, not 4014: a leading zero inside a
        thousands group is not a valid grouping, so the dot is the decimal mark
        there (NV-01, measured ١٠ ديسمبر ٢٠٢٦). This assertion used to pin the
        reader's old guess instead of the value the evidence decides between.
        """
        reading = orient_amount("٤١٠.٤٠", line="الإجمالي:")
        assert reading.value == Decimal("410.40")
        assert reading.alternative == Decimal("4.014")

    def test_a_visual_line_takes_the_mirror(self) -> None:
        """٠٤.٠١٤ on a line whose words are mirrored is 410.40."""
        reading = orient_amount("٠٤.٠١٤", line="ﻲﻟﺎﻤﺟﻹﺍ")
        assert reading.value == Decimal("410.40")
        assert reading.code == "OMNI-NRM-020"

    def test_no_word_evidence_and_two_money_shapes_needs_confirmation(self) -> None:
        """Digits alone, both readings valid: the amount is not guessed."""
        reading = orient_amount("٠٤.٠٥", line="٠٤.٠٥")
        assert reading.value is None
        assert reading.code == "OMNI-NRM-022"
        assert reading.needs_confirmation

    def test_the_rule_is_in_the_catalogue_with_its_source(self) -> None:
        """The rule the person is shown is traceable."""
        found = rule("N-NUM-08")
        assert found.title_ar
        assert "Unicode" in found.source
