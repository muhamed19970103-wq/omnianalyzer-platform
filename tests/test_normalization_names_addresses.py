"""Names and addresses: a key to match on, and the display form kept as written."""

from __future__ import annotations

import pytest

from omni.normalization.names import read_address, read_name
from omni.rules.normalize import normalize_address, normalize_name

NAME_CORPUS = [
    "السيد أحمد محمد",
    "احمد محمد",
    "مُحَمَّد علي",
    "فاطمة حسن",
    "مصطفى كامل",
    "شركة النيل للتجارة",
]

ADDRESS_CORPUS = [
    "ش. النيل رقم 12",
    "ميدان التحرير",
    "ع. 4 الدور الثالث",
    "١٢ شارع الجمهورية",
]


class TestNames:
    """A name normalizes to a comparable key and keeps the written form beside it."""

    def test_the_honorific_is_split_and_kept(self) -> None:
        """The title is data, so it moves to its own field instead of vanishing."""
        reading = read_name("السيد أحمد")
        assert reading.honorific == "السيد"
        assert reading.display == "أحمد"
        assert reading.key == "احمد"

    def test_a_name_without_an_honorific_is_unchanged(self) -> None:
        """Nothing is stripped when nothing is there."""
        reading = read_name("أحمد")
        assert reading.honorific == ""
        assert reading.display == "أحمد"

    @pytest.mark.parametrize("value", NAME_CORPUS)
    def test_the_key_matches_the_rules_engine(self, value: str) -> None:
        """Two keys for one name would be two answers to the same question."""
        assert read_name(value).key == normalize_name(value).key
        assert read_name(value).display == normalize_name(value).display
        assert read_name(value).honorific == normalize_name(value).honorific

    def test_the_honorific_step_is_in_the_trace(self) -> None:
        """The user can see that the title was separated, not deleted."""
        assert "N-NM-01" in read_name("السيد أحمد").trace.considered

    def test_the_explanation_names_the_honorific(self) -> None:
        """The sentence says which title was separated."""
        assert "السيد" in read_name("السيد أحمد").explain_ar()

    def test_a_non_text_name_is_refused(self) -> None:
        """A number is not a name to fold."""
        with pytest.raises(TypeError):
            read_name(123)  # type: ignore[arg-type]


class TestAddresses:
    """Address abbreviations are expanded and every expansion is a recorded step."""

    def test_the_abbreviation_is_expanded(self) -> None:
        """«ش.» is «شارع», and the key says so."""
        reading = read_address("ش. النيل")
        assert reading.key.startswith("شارع")

    def test_the_building_number_is_lifted(self) -> None:
        """The number has its own field so it can be compared on its own."""
        reading = read_address("ش. النيل رقم 12")
        assert reading.building_number == "12"

    def test_an_address_without_a_number_has_none(self) -> None:
        """No number means no number, not a zero."""
        assert read_address("ميدان التحرير").building_number is None

    @pytest.mark.parametrize("value", ADDRESS_CORPUS)
    def test_the_key_matches_the_rules_engine(self, value: str) -> None:
        """The address key is the engine's key, character for character."""
        assert read_address(value).key == normalize_address(value).key

    def test_the_display_keeps_what_was_written(self) -> None:
        """The address the user recognises is the one in the source."""
        assert read_address("ش. النيل").display == "ش. النيل"

    def test_the_trace_records_the_expansion(self) -> None:
        """The abbreviation rule is named in the trace."""
        assert "N-AD-01" in read_address("ش. النيل").trace.considered
