"""The filter band: chips that really filter, a search that really searches."""

from __future__ import annotations

import re

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from omni.ui.components import Chip, FilterChipBar

CHIPS = (
    Chip("all", "كل الحسابات", True),
    Chip("debit", "مدين"),
    Chip("gap", "فرق غير مطابق", False, "danger", "12,450.00"),
)


@pytest.fixture(scope="module", autouse=True)
def app():
    """One application for the module, offscreen and right to left."""
    existing = QApplication.instance()
    application = existing if isinstance(existing, QApplication) else QApplication([])
    application.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
    return application


def test_a_chip_carries_its_value_beside_its_words() -> None:
    assert CHIPS[2].words == "فرق غير مطابق 12,450.00"
    assert CHIPS[0].words == "كل الحسابات"


def test_an_unknown_chip_tone_is_refused() -> None:
    with pytest.raises(ValueError, match="unknown tone"):
        Chip("x", "س", False, "purple")


def test_the_band_builds_one_chip_per_filter() -> None:
    band = FilterChipBar(CHIPS, "light")
    assert [chip.key for chip in band.chips] == ["all", "debit", "gap"]
    assert band.active_keys == ["all"]


def test_pressing_a_chip_turns_its_filter_on_and_says_so() -> None:
    band = FilterChipBar(CHIPS, "light")
    seen: list[tuple[str, bool]] = []
    band.chipToggled.connect(lambda key, active: seen.append((key, active)))
    band.chip("debit").click()
    assert seen == [("debit", True)]
    assert band.active_keys == ["all", "debit"]
    band.chip("debit").click()
    assert seen[-1] == ("debit", False)
    assert band.active_keys == ["all"]


def test_turning_a_filter_on_from_code_does_not_pretend_a_click() -> None:
    band = FilterChipBar(CHIPS, "light")
    seen: list[tuple[str, bool]] = []
    band.chipToggled.connect(lambda key, active: seen.append((key, active)))
    band.set_active("gap", True)
    assert seen == []
    assert band.active_keys == ["all", "gap"]


def test_the_search_field_hands_over_what_was_typed() -> None:
    band = FilterChipBar(CHIPS, "light")
    seen: list[str] = []
    band.searchChanged.connect(seen.append)
    band.search.setText("بنك")
    assert seen == ["بنك"]
    assert band.search_text == "بنك"


def test_the_band_asks_for_the_three_actions() -> None:
    band = FilterChipBar(CHIPS, "light")
    asked: list[str] = []
    band.columnsRequested.connect(lambda: asked.append("columns"))
    band.exportRequested.connect(lambda: asked.append("export"))
    band.collapseRequested.connect(lambda: asked.append("collapse"))
    band.columns.click()
    band.export.click()
    band.collapse.click()
    assert asked == ["columns", "export", "collapse"]


def test_every_word_on_the_band_comes_from_the_catalog() -> None:
    band = FilterChipBar(CHIPS, "light")
    words = [
        band.search.placeholderText(),
        band.columns.text(),
        band.export.text(),
        band.collapse.text(),
    ]
    for word in words:
        assert word
        assert re.search(r"[A-Za-z]", word) is None, word


def test_a_chip_nobody_built_is_refused() -> None:
    band = FilterChipBar(CHIPS, "light")
    with pytest.raises(KeyError):
        band.chip("nowhere")


def test_the_band_repaints_in_the_other_mode() -> None:
    band = FilterChipBar(CHIPS, "light")
    band.set_theme("dark")
    assert band.mode == "dark"
    assert band.chips[0].mode == "dark"
