"""Unit conversion tests against the downloaded NIST table."""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

import pytest

from omni.engineering.units import ABSOLUTE_ZERO_K, UnitError, UnitTable, load_table

TABLE = Path("config/units/units.json")


@pytest.fixture(scope="module")
def table() -> UnitTable:
    """The shipped unit table."""
    return load_table(TABLE)


class TestKnownAnswers:
    """Each factor is the one printed in NIST SP 811 Appendix B.9."""

    @pytest.mark.parametrize(
        ("value", "unit_from", "unit_to", "expected"),
        [
            ("1", "inch", "meter", Decimal("0.0254")),
            ("12", "inch", "meter", Decimal("0.3048")),
            ("1", "foot", "meter", Decimal("0.3048")),
            ("1", "yard", "meter", Decimal("0.9144")),
            ("1", "mile", "meter", Decimal("1609.344")),
            ("1", "pound_avoirdupois", "kilogram", Decimal("0.4535924")),
            ("16", "ounce_avoirdupois", "kilogram", Decimal("0.45359232")),
            ("1", "tonne", "kilogram", Decimal("1000")),
            ("1", "bar", "pascal", Decimal("100000")),
            ("1", "psi", "pascal", Decimal("6894.757")),
            ("1", "btu_it", "joule", Decimal("1055.056")),
            ("1", "calorie_th", "joule", Decimal("4.184")),
            ("1", "kilowatt_hour", "joule", Decimal("3600000")),
            ("1", "cubic_foot", "cubic_meter", Decimal("0.02831685")),
            ("1", "cubic_inch", "cubic_meter", Decimal("0.00001638706")),
            ("1", "cubic_yard", "cubic_meter", Decimal("0.7645549")),
            ("1000", "liter", "cubic_meter", Decimal("1.000")),
        ],
    )
    def test_factors(
        self, table: UnitTable, value: str, unit_from: str, unit_to: str, expected: Decimal
    ) -> None:
        """The conversion equals the factor printed in the source."""
        assert table.convert(value, unit_from, unit_to) == expected

    def test_inverse_is_used_and_named(self, table: UnitTable) -> None:
        """Meters to inches uses the inverse and says so in the citation."""
        row = table.conversion("meter", "inch")
        assert row.citation.startswith("inverse of")
        assert table.convert("1", "meter", "inch").quantize(Decimal("0.000001")) == Decimal(
            "39.370079"
        )

    def test_every_factor_round_trips(self, table: UnitTable) -> None:
        """Every factor converts there and back to the same value."""
        raw = json.loads(TABLE.read_text(encoding="utf-8"))
        for row in raw["conversions"]:
            forward = table.convert("1", row["from"], row["to"])
            back = table.convert(forward, row["to"], row["from"])
            assert abs(back - Decimal("1")) < Decimal("1e-12"), row["from"]


class TestTemperature:
    """Temperature is a formula, and absolute zero is a wall."""

    @pytest.mark.parametrize(
        ("value", "unit_from", "unit_to", "expected"),
        [
            ("0", "degree_celsius", "kelvin", Decimal("273.15")),
            ("32", "degree_fahrenheit", "degree_celsius", Decimal("0")),
            ("212", "degree_fahrenheit", "degree_celsius", Decimal("100")),
            ("-273.15", "degree_celsius", "kelvin", Decimal("0.00")),
            ("0", "kelvin", "degree_celsius", Decimal("-273.15")),
        ],
    )
    def test_known_answers(
        self, table: UnitTable, value: str, unit_from: str, unit_to: str, expected: Decimal
    ) -> None:
        """The formula gives the textbook answer."""
        assert table.convert(value, unit_from, unit_to) == expected

    def test_below_absolute_zero_is_refused(self, table: UnitTable) -> None:
        """A temperature below zero kelvin is refused, not converted."""
        with pytest.raises(UnitError, match="below absolute zero"):
            table.convert("-274", "degree_celsius", "kelvin")

    def test_absolute_zero_constant(self) -> None:
        """The wall sits at zero kelvin."""
        assert Decimal("0") == ABSOLUTE_ZERO_K


class TestRefusals:
    """The table refuses what it cannot stand behind."""

    def test_unknown_unit(self, table: UnitTable) -> None:
        """A unit that is not in the table has no factor."""
        with pytest.raises(UnitError, match="no factor"):
            table.convert("1", "furlong", "meter")

    def test_float_is_refused(self, table: UnitTable) -> None:
        """A float value is refused, as everywhere in this project."""
        with pytest.raises(UnitError, match="float"):
            table.convert(1.5, "inch", "meter")

    def test_source_without_hash_is_refused(self, tmp_path: Path) -> None:
        """A table whose source has no document hash is refused."""
        raw = json.loads(TABLE.read_text(encoding="utf-8"))
        raw["sources"][0]["document_sha256"] = ""
        path = tmp_path / "units.json"
        path.write_text(json.dumps(raw), encoding="utf-8")
        with pytest.raises(UnitError, match="document hash"):
            load_table(path)

    def test_conversion_citing_unknown_source_is_refused(self, tmp_path: Path) -> None:
        """A factor whose source is not carried is refused."""
        raw = json.loads(TABLE.read_text(encoding="utf-8"))
        raw["conversions"][0]["source_id"] = "nowhere"
        path = tmp_path / "units.json"
        path.write_text(json.dumps(raw), encoding="utf-8")
        with pytest.raises(UnitError, match="unknown source"):
            load_table(path)


class TestAddedUnits:
    """The four units read from the same appendix in version 2026.2.0."""

    def test_us_liquid_gallon(self, table: UnitTable) -> None:
        """One U.S. gallon is 3.785412 litres, from the printed cubic-metre factor."""
        cubic = table.convert(Decimal("1"), "gallon_us", "cubic_meter")
        assert cubic == Decimal("0.003785412")
        assert table.convert(Decimal("1"), "gallon_us", "liter") == Decimal("3.785412")

    def test_standard_atmosphere(self, table: UnitTable) -> None:
        """One standard atmosphere is 101 325 pascals exactly as printed."""
        assert table.convert(Decimal("1"), "atmosphere_standard", "pascal") == Decimal("101325")

    def test_inch_of_mercury(self, table: UnitTable) -> None:
        """The conventional inch of mercury is 3386.389 pascals."""
        assert table.convert(Decimal("1"), "inch_of_mercury", "pascal") == Decimal("3386.389")

    def test_millimeter_of_mercury(self, table: UnitTable) -> None:
        """The conventional millimetre of mercury is 133.3224 pascals."""
        assert table.convert(Decimal("1"), "millimeter_of_mercury", "pascal") == Decimal("133.3224")

    def test_nothing_is_left_unlisted(self, table: UnitTable) -> None:
        """Every unit the pack used to call unsupported is now in the table."""
        raw = json.loads(TABLE.read_text(encoding="utf-8"))
        assert raw["unsupported"] == []
        for name in (
            "gallon_us",
            "atmosphere_standard",
            "inch_of_mercury",
            "millimeter_of_mercury",
        ):
            assert table.convert(Decimal("1"), name, name) == Decimal("1")
