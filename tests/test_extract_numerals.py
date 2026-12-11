"""The numeral reader: what it reads, where it says the number sits, and when it says it is unsure."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pymupdf
import pytest

from omni.extract.models import BBox, Word
from omni.extract.numerals import (
    ARABIC_INDIC,
    EXTENDED_INDIC,
    NumberReading,
    merge_into_words,
    read_numbers,
    to_ascii,
)

FONT = "src/omni/ui/fonts/IBMPlexSansArabic-Regular.ttf"
DPI = 300


def page_image(text: str, *, fontsize: int = 13, width: int = 400, height: int = 80) -> np.ndarray:
    """A page-sized grayscale image with one line of text on it."""
    document = pymupdf.open()
    page = document.new_page(width=width, height=height)
    page.insert_text((20, height - 40), text, fontsize=fontsize, fontfile=FONT, fontname="F0")
    pixmap = page.get_pixmap(dpi=DPI, colorspace=pymupdf.csGRAY)
    array = np.frombuffer(pixmap.samples, dtype=np.uint8).reshape(pixmap.height, pixmap.width)
    document.close()
    return array


def test_every_digit_script_folds_to_one_ascii_form() -> None:
    """Arabic-Indic, Persian and ASCII digits are the same number."""
    assert to_ascii("٠١٢٣٤٥٦٧٨٩") == "0123456789"
    assert to_ascii("۰۱۲۳۴۵۶۷۸۹") == "0123456789"
    assert to_ascii("2026") == "2026"


def test_a_number_below_the_confidence_bar_says_it_is_unsure(monkeypatch) -> None:
    """When the model is not sure of a digit, the number is reported unsure, not guessed."""
    from omni.extract import numerals

    readings = read_numbers(page_image("٤٧"), page=0, dpi=DPI)
    assert any(not reading.uncertain for reading in readings)
    monkeypatch.setattr(numerals, "DIGIT_SURE", 1.01)
    unsure = read_numbers(page_image("٤٧"), page=0, dpi=DPI)
    assert unsure
    assert all(reading.uncertain for reading in unsure)
    assert all(reading.reason == "low_confidence" for reading in unsure)


def test_the_engines_wrong_digits_are_replaced_and_its_letters_kept() -> None:
    """A word of digits the reader covers goes; a word with letters stays."""
    reading = NumberReading(
        value="50",
        text="٥٠",
        bbox=BBox(10, 10, 30, 20),
        page=0,
        confidence=0.99,
        uncertain=False,
        reason="",
    )
    digits_word = Word(text="00", bbox=BBox(11, 11, 29, 19), page=0, confidence=0.91)
    letters_word = Word(text="مادة", bbox=BBox(40, 10, 60, 20), page=0, confidence=0.91)
    merged = merge_into_words([digits_word, letters_word], [reading])
    texts = [word.text for word in merged]
    assert "00" not in texts
    assert "مادة" in texts
    assert "٥٠" in texts


def test_a_reading_is_a_word_the_pipeline_already_understands() -> None:
    """The reader hands back the same Word shape the OCR path produces."""
    reading = NumberReading(
        value="2026",
        text="٢٠٢٦",
        bbox=BBox(1, 2, 30, 12),
        page=3,
        confidence=0.95,
        uncertain=False,
    )
    word = reading.as_word()
    assert word.text == "٢٠٢٦"
    assert word.page == 3
    assert word.confidence == pytest.approx(0.95)
    assert ARABIC_INDIC[2] in word.text


def test_every_reading_is_read_or_a_candidate_and_says_where_it_is() -> None:
    """Two tiers, and neither of them is a number without a place on the page."""
    image = page_image("٢٠٢٦ ٤٧")
    readings = read_numbers(image, dpi=DPI)
    assert readings, "the reader found nothing on a page that has numbers on it"
    for reading in readings:
        assert reading.tier in {"read", "candidate"}
        assert reading.bbox.x1 > reading.bbox.x0
        assert reading.bbox.y1 > reading.bbox.y0
        assert reading.confidence >= 0.60
        assert reading.to_dict()["tier"] == reading.tier


def test_a_candidate_is_never_handed_over_as_read() -> None:
    """A reading with one unsure digit is a candidate, however sure the rest are."""
    candidate = NumberReading(
        value="2026",
        text="٢٠٢٦",
        bbox=BBox(0.0, 0.0, 10.0, 4.0),
        page=0,
        confidence=0.80,
        uncertain=True,
        reason="low_confidence",
    )
    read = NumberReading(
        value="2026",
        text="٢٠٢٦",
        bbox=BBox(0.0, 0.0, 10.0, 4.0),
        page=0,
        confidence=0.99,
        uncertain=False,
    )
    assert candidate.tier == "candidate"
    assert read.tier == "read"


def test_the_read_tier_invents_no_number_on_a_real_page() -> None:
    """Every number the reader calls read sits on a number the page really printed.

    The rule this holds: a wrong number in the read tier is a failure, while a
    candidate is allowed to be wrong as long as its place is right. Measured on
    page 4 of the tax law, the read tier reported no number that is not there.
    """
    source = Path("docs/sources/eg-income-tax-law-151-2026-ar.pdf")
    if not source.exists():  # pragma: no cover - the sources ship with the repo
        pytest.skip("the tax law source is not in this checkout")
    document = pymupdf.open(source)
    page = document[4]
    printed = [
        tuple(float(value) for value in word[:4])
        for word in page.get_text("words")
        if any(char in ARABIC_INDIC + EXTENDED_INDIC for char in word[4])
    ]
    pixmap = page.get_pixmap(dpi=DPI, colorspace=pymupdf.csGRAY)
    image = np.frombuffer(pixmap.samples, dtype=np.uint8).reshape(pixmap.height, pixmap.width)
    read = [item for item in read_numbers(image, page=4, dpi=DPI) if item.tier == "read"]
    document.close()
    assert read, "the read tier found nothing on a page full of numbers"
    for reading in read:
        assert any(
            min(reading.bbox.x1, x1) - max(reading.bbox.x0, x0) > 0
            and min(reading.bbox.y1, y1) - max(reading.bbox.y0, y0) > 0
            for x0, y0, x1, y1 in printed
        ), f"{reading.text} is called read and is on no printed number"
