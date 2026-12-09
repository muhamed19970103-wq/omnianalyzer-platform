"""Unit-aware arithmetic, tolerance and BOM roll-up."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest

from omni.engineering.bom import BomError, explode
from omni.engineering.calc import CalcError, Quantity
from omni.engineering.tolerance import check, check_many
from omni.engineering.units import UnitTable, load_table

TABLE = Path("config/units/units.json")


@pytest.fixture(scope="module")
def table() -> UnitTable:
    """The shipped unit table."""
    return load_table(TABLE)


class TestQuantity:
    """Quantities add within a dimension and refuse across dimensions."""

    def test_add_converts_to_the_first_unit(self, table: UnitTable) -> None:
        """One foot plus six inches is 1.5 foot."""
        total = Quantity(Decimal("1"), "foot").add(table, Quantity(Decimal("6"), "inch"))
        assert total.unit == "foot"
        assert total.value == Decimal("1.5")

    def test_subtract(self, table: UnitTable) -> None:
        """Two pounds minus eight ounces is 1.5 pound to four places.

        The chain runs through the kilogram, and both factors are printed to
        seven digits, so the result is 1.5 to four places rather than exactly.
        """
        result = Quantity(Decimal("2"), "pound_avoirdupois").subtract(
            table, Quantity(Decimal("8"), "ounce_avoirdupois")
        )
        assert result.value.quantize(Decimal("0.0001")) == Decimal("1.5000")

    def test_scale_and_divide(self) -> None:
        """Scaling and dividing keep the unit."""
        quantity = Quantity(Decimal("3"), "meter")
        assert quantity.scale("2").value == Decimal("6")
        assert quantity.divide_by("4").value == Decimal("0.75")

    def test_ratio(self, table: UnitTable) -> None:
        """One meter over 25 inches is about 1.5748."""
        ratio = Quantity(Decimal("1"), "meter").ratio(table, Quantity(Decimal("25"), "inch"))
        assert ratio.quantize(Decimal("0.0001")) == Decimal("1.5748")

    def test_compare(self, table: UnitTable) -> None:
        """Twelve inches equals one foot."""
        assert Quantity(Decimal("12"), "inch").compare(table, Quantity(Decimal("1"), "foot")) == 0

    def test_cross_dimension_is_refused(self, table: UnitTable) -> None:
        """A length and a mass cannot be added."""
        with pytest.raises(CalcError, match="cannot combine"):
            Quantity(Decimal("1"), "meter").add(table, Quantity(Decimal("1"), "kilogram"))

    def test_float_quantity_is_refused(self) -> None:
        """A float amount is refused."""
        with pytest.raises(CalcError, match="float"):
            Quantity(1.5, "meter")  # type: ignore[arg-type]

    def test_division_by_zero_is_refused(self) -> None:
        """Dividing by zero is refused with a reason."""
        with pytest.raises(CalcError, match="division by zero"):
            Quantity(Decimal("1"), "meter").divide_by("0")


class TestTolerance:
    """Each check says which tolerance carried it and how much room is left."""

    def test_pass_by_absolute(self) -> None:
        """100.4 against 100 with 0.5 absolute passes by absolute with 0.1 margin."""
        result = check("100.4", "100", unit="mm", absolute_tolerance="0.5")
        assert result.passed
        assert result.passed_by == "absolute"
        assert result.margin == Decimal("0.1")

    def test_pass_by_relative(self) -> None:
        """100.6 against 100 with 1% relative passes by relative with 0.4 margin."""
        result = check(
            "100.6", "100", unit="mm", absolute_tolerance="0.1", relative_tolerance="0.01"
        )
        assert result.passed
        assert result.passed_by == "relative"
        assert result.margin == Decimal("0.4")

    def test_fail_reports_negative_margin(self) -> None:
        """102 against 100 with 0.5 and 1% fails, and the margin is negative."""
        result = check("102", "100", unit="mm", absolute_tolerance="0.5", relative_tolerance="0.01")
        assert not result.passed
        assert result.passed_by == ""
        assert result.margin < Decimal("0")
        assert result.difference == Decimal("2")

    def test_exact_match_passes(self) -> None:
        """A zero difference passes under a zero tolerance."""
        assert check("5", "5").passed

    def test_negative_tolerance_is_refused(self) -> None:
        """A negative tolerance is refused."""
        with pytest.raises(Exception, match="cannot be negative"):
            check("1", "1", absolute_tolerance="-1")

    def test_check_many_counts_failures(self) -> None:
        """Two rows pass and one fails; the count says so."""
        rows = [
            {"measured": "100.1", "nominal": "100"},
            {"measured": "100.2", "nominal": "100"},
            {"measured": "101.0", "nominal": "100"},
        ]
        report = check_many(rows, unit="mm", absolute_tolerance="0.5")
        assert report["count"] == 3
        assert report["failures"] == 1


class TestBom:
    """The roll-up multiplies down the path and refuses cycles."""

    def _edges(self) -> list[dict]:
        return [
            {"parent": "bike", "child": "frame", "quantity": "1"},
            {"parent": "bike", "child": "wheel", "quantity": "2"},
            {"parent": "wheel", "child": "spoke", "quantity": "32"},
            {"parent": "wheel", "child": "rim", "quantity": "1"},
        ]

    def test_two_levels(self) -> None:
        """Two wheels of 32 spokes each is 64 spokes."""
        report = explode(self._edges(), root="bike")
        assert report["totals"]["spoke"] == "64"
        assert report["totals"]["rim"] == "2"
        assert report["totals"]["frame"] == "1"

    def test_depth(self) -> None:
        """Spokes sit at depth 2 and the frame at depth 1."""
        report = explode(self._edges(), root="bike")
        assert report["depth"]["spoke"] == 2
        assert report["depth"]["frame"] == 1

    def test_multiplier(self) -> None:
        """Three bikes need 192 spokes."""
        report = explode(self._edges(), root="bike", multiplier="3")
        assert report["totals"]["spoke"] == "192"

    def test_cycle_is_refused(self) -> None:
        """A cycle is refused with the path that closes it."""
        edges = [
            {"parent": "a", "child": "b", "quantity": "1"},
            {"parent": "b", "child": "a", "quantity": "1"},
        ]
        with pytest.raises(BomError, match="cycle in BOM"):
            explode(edges, root="a")

    def test_unknown_root_is_refused(self) -> None:
        """A root that appears in no edge is refused."""
        with pytest.raises(BomError, match="does not appear"):
            explode(self._edges(), root="car")

    def test_non_positive_quantity_is_refused(self) -> None:
        """A zero quantity edge is refused."""
        with pytest.raises(BomError, match="non-positive"):
            explode([{"parent": "a", "child": "b", "quantity": "0"}], root="a")

    def test_shared_child_is_summed(self) -> None:
        """A child used by two parents is summed across both."""
        edges = [
            {"parent": "top", "child": "left", "quantity": "1"},
            {"parent": "top", "child": "right", "quantity": "1"},
            {"parent": "left", "child": "bolt", "quantity": "4"},
            {"parent": "right", "child": "bolt", "quantity": "6"},
        ]
        assert explode(edges, root="top")["totals"]["bolt"] == "10"
