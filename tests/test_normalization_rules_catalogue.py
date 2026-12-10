"""The normalization rule catalogue: every rule named, explained in Arabic, sourced."""

from __future__ import annotations

import pytest

from omni.normalization.rules import (
    RETRIEVED_ON,
    RULES,
    UnknownRuleError,
    all_rules,
    catalogue_ar,
    catalogue_dict,
    explain,
    rule,
    rules_for,
)

ARABIC_RANGE = ("\u0600", "\u06ff")


def _has_arabic(text: str) -> bool:
    return any(ARABIC_RANGE[0] <= char <= ARABIC_RANGE[1] for char in text)


class TestCatalogueCompleteness:
    """Every rule carries an id, an Arabic title and why, a source and the date it was read."""

    def test_every_rule_has_an_arabic_title_and_reason(self) -> None:
        """A rule the user cannot read in their own language is not explainable."""
        for item in all_rules():
            assert _has_arabic(item.title_ar), item.id
            assert _has_arabic(item.why_ar), item.id
            assert len(item.why_ar) > 20, item.id

    def test_every_rule_cites_a_source(self) -> None:
        """A rule without a source cannot be reviewed, so it cannot be defended."""
        for item in all_rules():
            assert item.source.strip(), item.id
            assert len(item.source) > 5, item.id

    def test_the_source_date_is_recorded_once(self) -> None:
        """Every source in the catalogue was read on the same declared date."""
        assert RETRIEVED_ON == "2026-12-09"

    def test_every_rule_has_an_example_that_changes(self) -> None:
        """An example where nothing changes teaches the reader nothing.

        A reading rule is exempt: it says what a value means and leaves the
        characters alone, so its example shows the reading it produced.
        """
        for item in all_rules():
            assert item.example_before, item.id
            assert item.example_after, item.id
            if not item.example_is_a_reading:
                assert item.example_before != item.example_after, item.id

    def test_rule_ids_are_unique(self) -> None:
        """Two rules with one id would make a trace ambiguous."""
        ids = [item.id for item in all_rules()]
        assert len(ids) == len(set(ids))

    def test_every_rule_declares_a_known_scope(self) -> None:
        """The scope is what a caller filters on; an invented one matches nothing."""
        scopes = {item.scope for item in all_rules()}
        expected = {"text", "number", "money", "date", "name", "address", "currency", "checksum"}
        assert scopes <= expected


class TestCatalogueAccess:
    """Looking a rule up by id, by key and by scope."""

    def test_a_rule_is_found_by_id(self) -> None:
        """The trace names rules by id, so lookup by id has to work."""
        assert rule("N-AR-05").key == "alef_forms"

    def test_an_unknown_rule_id_is_refused(self) -> None:
        """A trace that names a rule nobody wrote is a bug, not a warning."""
        with pytest.raises(UnknownRuleError):
            rule("N-XX-99")

    def test_rules_can_be_filtered_by_scope(self) -> None:
        """The interface shows the rules of one kind of value at a time."""
        text_rules = rules_for("text")
        assert text_rules
        assert all(item.scope == "text" for item in text_rules)

    def test_the_catalogue_reads_as_arabic_text(self) -> None:
        """A report can print the whole catalogue for a user."""
        text = catalogue_ar()
        assert text.count("\n") == len(all_rules()) - 1
        assert _has_arabic(text)
        assert "N-AR-01" in text

    def test_the_catalogue_can_be_serialised_for_the_interface(self) -> None:
        """The interface reads the catalogue as data, not as a paragraph."""
        rows = catalogue_dict()
        assert len(rows) == len(RULES)
        assert {"id", "title_ar", "why_ar", "source", "source_retrieved_on"} <= set(rows[0])

    def test_explaining_one_rule_names_it_and_its_source(self) -> None:
        """One sentence per rule, with the id and the source inside it."""
        sentence = explain("N-AR-10")
        assert "N-AR-10" in sentence
        assert "Unicode" in sentence
        assert _has_arabic(sentence)
