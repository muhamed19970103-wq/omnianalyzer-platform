"""SPC constants tests: the table is published, cross-checked, and self-consistent."""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

import pytest

from omni.engineering.spc import (
    SpcError,
    SpcTable,
    capability,
    load_table,
    western_electric,
)

TABLE = Path("config/spc/constants.json")


@pytest.fixture(scope="module")
def table() -> SpcTable:
    """The shipped constants table."""
    return load_table(TABLE)


class TestTable:
    """The constants are the published ones."""

    def test_covers_two_to_twenty_five(self, table: SpcTable) -> None:
        """Sizes 2 through 25 are covered, 24 sizes."""
        assert table.sizes == tuple(range(2, 26))

    @pytest.mark.parametrize(
        ("n", "name", "expected"),
        [
            (2, "A2", "1.8800"),
            (2, "d2", "1.1284"),
            (2, "D4", "3.2665"),
            (5, "A2", "0.5768"),
            (5, "d2", "2.3259"),
            (5, "D4", "2.1145"),
            (10, "A2", "0.3083"),
            (25, "d2", "3.9306"),
            (25, "A2", "0.1526"),
            (2, "c4", "0.7979"),
        ],
    )
    def test_constants(self, table: SpcTable, n: int, name: str, expected: str) -> None:
        """A handful of printed values match the table."""
        assert table.constant(n, name) == Decimal(expected)

    def test_a2_identity_holds_for_every_row(self, table: SpcTable) -> None:
        """A2 equals 3/(d2*sqrt(n)) within the declared tolerance for every size."""
        for n in table.sizes:
            a2 = table.constant(n, "A2")
            d2 = table.constant(n, "d2")
            expected = Decimal(3) / (d2 * Decimal(n).sqrt())
            assert abs(expected - a2) <= Decimal("0.001")

    def test_cross_check_recorded(self) -> None:
        """The file records a cross-check against the second document with no disagreements."""
        raw = json.loads(TABLE.read_text(encoding="utf-8"))
        cross = raw["cross_check"]
        assert cross["compared"] == 44
        assert cross["disagreements"] == 0
        assert cross["tolerance"] == "0.001"

    def test_sources_carry_hashes(self) -> None:
        """Both source documents carry a SHA-256."""
        raw = json.loads(TABLE.read_text(encoding="utf-8"))
        for source in raw["sources"]:
            assert len(source["document_sha256"]) == 64
            assert source["fetched_at"] == "2026-12-08"


class TestLimits:
    """Control limits come from the table's constants."""

    def test_xbar_and_r_limits(self, table: SpcTable) -> None:
        """n=5, mean 100 and mean range 10 give UCL 105.768 and R UCL 21.145."""
        limits = table.xbar_r_limits(5, xbar="100", rbar="10")
        assert limits["xbar"].upper == Decimal("105.7680")
        assert limits["xbar"].lower == Decimal("94.2320")
        assert limits["r"].upper == Decimal("21.1450")
        assert limits["r"].lower == Decimal("0.0000")

    def test_unknown_size_is_refused(self, table: SpcTable) -> None:
        """A subgroup size outside 2..25 has no constants."""
        with pytest.raises(SpcError, match="no constants for subgroup size 26"):
            table.constant(26, "A2")

    def test_unknown_constant_is_refused(self, table: SpcTable) -> None:
        """A constant name the table lacks is refused."""
        with pytest.raises(SpcError, match="is not in the table"):
            table.constant(5, "Z9")


class TestRefusals:
    """A row that contradicts its own formula is refused at load."""

    def test_bad_a2_row_is_refused(self, tmp_path: Path) -> None:
        """An A2 that does not match 3/(d2*sqrt(n)) stops the table loading."""
        raw = json.loads(TABLE.read_text(encoding="utf-8"))
        raw["constants"][3]["A2"] = "9.9999"
        path = tmp_path / "constants.json"
        path.write_text(json.dumps(raw), encoding="utf-8")
        with pytest.raises(SpcError, match="contradicts"):
            load_table(path)

    def test_source_without_hash_is_refused(self, tmp_path: Path) -> None:
        """A table whose source has no hash is refused."""
        raw = json.loads(TABLE.read_text(encoding="utf-8"))
        raw["sources"][0]["document_sha256"] = ""
        path = tmp_path / "constants.json"
        path.write_text(json.dumps(raw), encoding="utf-8")
        with pytest.raises(SpcError, match="document hash"):
            load_table(path)


class TestCapability:
    """Cp and Cpk come from the table's d2, not from a remembered sigma."""

    def test_sigma_is_rbar_over_the_table_d2(self, table: SpcTable) -> None:
        """The within-subgroup sigma is R-bar / d2 for the same n."""
        result = capability(
            table, 5, mean="10", rbar="1", upper_specification="12", lower_specification="8"
        )
        expected = (Decimal("1") / table.constant(5, "d2")).quantize(Decimal("0.0001"))
        assert result.sigma == expected

    def test_symmetric_specification_gives_equal_indexes(self, table: SpcTable) -> None:
        """A centred process has Cp equal to Cpk."""
        result = capability(
            table, 5, mean="10", rbar="1", upper_specification="12", lower_specification="8"
        )
        assert result.cp == result.cpk
        assert result.cp == Decimal("1.5506")

    def test_off_centre_process_has_lower_cpk(self, table: SpcTable) -> None:
        """Cpk measures the nearer limit, so an off-centre mean lowers it."""
        result = capability(
            table, 5, mean="10.5", rbar="1", upper_specification="12", lower_specification="8"
        )
        sigma = Decimal("1") / table.constant(5, "d2")
        assert result.cpk < result.cp
        assert result.cpk == (Decimal("1.5") / (Decimal(3) * sigma)).quantize(Decimal("0.0001"))

    def test_inverted_specification_is_refused(self, table: SpcTable) -> None:
        """A lower limit above the upper one is not a specification."""
        with pytest.raises(SpcError, match="above the lower one"):
            capability(
                table, 5, mean="10", rbar="1", upper_specification="8", lower_specification="12"
            )

    def test_zero_range_is_refused(self, table: SpcTable) -> None:
        """No spread means no sigma to divide by."""
        with pytest.raises(SpcError, match="no sigma"):
            capability(
                table, 5, mean="10", rbar="0", upper_specification="12", lower_specification="8"
            )

    def test_to_dict_is_json_safe(self, table: SpcTable) -> None:
        """Every number leaves as a string."""
        payload = capability(
            table, 5, mean="10", rbar="1", upper_specification="12", lower_specification="8"
        ).to_dict()
        assert payload["cp"] == "1.5506"
        assert payload["n"] == 5


class TestWesternElectric:
    """Each published rule fires on its own pattern and names the point."""

    CENTRE = "10"
    SIGMA = "0.5"

    def _hits(self, points: list[str]) -> set[int]:
        hits = western_electric(points, centre=self.CENTRE, sigma=self.SIGMA)
        return {hit.rule for hit in hits}

    def test_rule_1_beyond_three_sigma(self) -> None:
        """A point at 3.5 sigma is out of control."""
        assert 1 in self._hits(["10.1", "11.75"])

    def test_rule_2_nine_on_one_side(self) -> None:
        """Nine consecutive points above the centre line."""
        assert 2 in self._hits(["10.2"] * 9)

    def test_rule_3_six_rising(self) -> None:
        """Six points in one direction."""
        assert 3 in self._hits(["10.0", "10.1", "10.2", "10.3", "10.4", "10.5"])

    def test_rule_4_fourteen_alternating(self) -> None:
        """Fourteen points that keep changing direction."""
        points = ["10.1" if index % 2 == 0 else "9.9" for index in range(14)]
        assert 4 in self._hits(points)

    def test_rule_5_two_of_three_beyond_two_sigma(self) -> None:
        """Two of three points past two sigma on the same side."""
        assert 5 in self._hits(["11.3", "10.1", "11.3"])

    def test_rule_6_four_of_five_beyond_one_sigma(self) -> None:
        """Four of five points past one sigma on the same side."""
        assert 6 in self._hits(["10.6", "10.7", "10.1", "10.6", "10.7"])

    def test_rule_7_fifteen_within_one_sigma(self) -> None:
        """Fifteen points hugging the centre line, which hides a shift."""
        assert 7 in self._hits(["10.1"] * 15)

    def test_rule_8_eight_beyond_one_sigma(self) -> None:
        """Eight points outside one sigma on either side, a mixture."""
        points = ["10.7" if index % 2 == 0 else "9.3" for index in range(8)]
        assert 8 in self._hits(points)

    def test_a_settled_series_has_no_hits(self) -> None:
        """Ordinary variation around the centre triggers nothing."""
        assert self._hits(["10.1", "9.9", "10.05", "9.95", "10.02"]) == set()

    def test_hits_are_ordered_by_point(self) -> None:
        """A reader reads the chart left to right."""
        hits = western_electric(["10.1", "11.75", "10.1", "11.75"], centre="10", sigma="0.5")
        assert [hit.index for hit in hits] == sorted(hit.index for hit in hits)

    def test_no_points_is_refused(self) -> None:
        """There is nothing to test."""
        with pytest.raises(SpcError, match="no points"):
            western_electric([], centre="10", sigma="0.5")

    def test_zero_sigma_is_refused(self) -> None:
        """No band means no rule can be evaluated."""
        with pytest.raises(SpcError, match="no band"):
            western_electric(["10"], centre="10", sigma="0")
