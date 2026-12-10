"""Tests for transfer-pricing data prep and audit-file readiness."""

from __future__ import annotations

import pytest

from omni.fiscal.auditfile import DEFAULT_CHECKLIST, readiness
from omni.fiscal.settings import MoneySettings
from omni.fiscal.transferpricing import TransferPricingError, prepare


class TestTransferPricing:
    """The file is assembled from facts, and gaps are named with their amounts."""

    def _rows(self) -> list[dict]:
        return [
            {
                "counterparty": "شركة شقيقة",
                "category": "خدمات إدارية",
                "amount": "120000",
                "documented": True,
            },
            {
                "counterparty": "شركة شقيقة",
                "category": "إيجار",
                "amount": "80000",
                "documented": False,
            },
            {"counterparty": "مالك", "category": "قرض", "amount": "500000", "documented": True},
        ]

    def test_totals_and_shares(self) -> None:
        """700,000 of related-party transactions against 1,400,000 revenue is 50%."""
        report = prepare(self._rows(), revenue="1400000")
        assert report["total"] == "700000"
        assert report["share_of_revenue_percent"] == "50.00"

    def test_grouping(self) -> None:
        """Two counterparties and three categories are grouped with their totals."""
        report = prepare(self._rows(), revenue="1400000")
        assert report["by_counterparty"] == {"شركة شقيقة": "200000", "مالك": "500000"}
        assert report["by_category"]["إيجار"] == "80000"

    def test_documentation_gap_is_listed(self) -> None:
        """The undocumented 80,000 is a gap when the threshold is 50,000."""
        report = prepare(self._rows(), revenue="1400000", documentation_threshold="50000")
        assert report["documentation_gap_count"] == 1
        assert report["documentation_gaps"][0]["amount"] == "80000"

    def test_threshold_hides_small_gaps_only(self) -> None:
        """With a 100,000 threshold the 80,000 gap is below it and not listed."""
        report = prepare(self._rows(), revenue="1400000", documentation_threshold="100000")
        assert report["documentation_gap_count"] == 0

    def test_missing_field_is_refused(self) -> None:
        """A transaction without a counterparty is refused."""
        with pytest.raises(TransferPricingError, match="missing 'counterparty'"):
            prepare([{"category": "x", "amount": "1", "documented": True}], revenue="10")

    def test_negative_revenue_is_refused(self) -> None:
        """Negative revenue makes the share meaningless and is refused."""
        with pytest.raises(TransferPricingError, match="revenue cannot be negative"):
            prepare([], revenue="-1")


class TestReadiness:
    """Every checklist item is reported, and a typo cannot raise the score."""

    def test_full_file_is_ready(self) -> None:
        """All twelve items present gives 100%."""
        report = readiness([key for key, _ in DEFAULT_CHECKLIST])
        assert report["readiness_percent"] == "100.00"
        assert report["is_ready"] is True

    def test_missing_items_are_named(self) -> None:
        """Two missing items out of twelve give 83.33% and are named."""
        present = [key for key, _ in DEFAULT_CHECKLIST][:-2]
        report = readiness(present)
        assert report["missing_count"] == 2
        assert report["readiness_percent"] == "83.33"
        assert report["is_ready"] is False

    def test_unknown_item_is_reported_not_counted(self) -> None:
        """An unknown key is listed as unknown and does not add to the score."""
        report = readiness(["trial_balance", "something_else"])
        assert report["unknown_items"] == ["something_else"]
        assert report["present_count"] == 1


class TestTransferPricingFlags:
    """F-01 and F-02: a documented flag and a percentage that must be exact."""

    def test_a_spreadsheet_flag_reads_as_a_flag(self) -> None:
        """F-01: a cell that says "false" is not a document.

        A CSV or a grid hands back the string "false", and every non-empty
        string is true, so truthiness reported the undocumented transaction as
        documented and the gap disappeared from the file.
        """
        rows = [
            {
                "counterparty": "شركة شقيقة",
                "category": "خدمات",
                "amount": "5000",
                "documented": "false",
            }
        ]
        report = prepare(rows, revenue="100000")
        assert report["transactions"][0]["documented"] is False
        assert report["documentation_gap_count"] == 1

    def test_the_arabic_no_is_a_no(self) -> None:
        """F-01: «لا» in a documented column means the same as false."""
        rows = [{"counterparty": "x", "category": "c", "amount": "1", "documented": "لا"}]
        assert prepare(rows, revenue="10")["documentation_gap_count"] == 1

    def test_an_unreadable_flag_is_refused_by_name(self) -> None:
        """F-01: a blank or "N/A" cell is refused, not guessed either way."""
        rows = [{"counterparty": "x", "category": "c", "amount": "1", "documented": "N/A"}]
        with pytest.raises(TransferPricingError, match="not a yes/no value"):
            prepare(rows, revenue="10")

    def test_the_share_rounds_half_up(self) -> None:
        """F-02: 123,450 of 1,000,000 is 12.345%, which is 12.35% half up.

        The decimal context's default is banker's rounding, which gave 12.34%.
        """
        rows = [{"counterparty": "x", "category": "c", "amount": "123450", "documented": True}]
        report = prepare(rows, revenue="1000000")
        assert report["share_of_revenue_percent"] == "12.35"
        assert report["share_rounding"] == {"law": "half_up", "places": 2}

    def test_the_share_follows_the_project_law(self) -> None:
        """F-02: a project that declares truncation gets 12.34%."""
        rows = [{"counterparty": "x", "category": "c", "amount": "123450", "documented": True}]
        report = prepare(rows, revenue="1000000", settings=MoneySettings(law="down"))
        assert report["share_of_revenue_percent"] == "12.34"

    def test_the_threshold_is_inclusive_and_says_so(self) -> None:
        """F-02b: an amount exactly at the threshold needs a document."""
        rows = [{"counterparty": "x", "category": "c", "amount": "50000", "documented": False}]
        report = prepare(rows, revenue="100000", documentation_threshold="50000")
        assert report["documentation_gap_count"] == 1
        assert report["threshold_inclusive"] is True


class TestReadinessIsDecimal:
    """F-03: the readiness share is a Decimal rounded half up, not a float."""

    def test_one_of_eight_hundred_is_a_half_up_share(self) -> None:
        """1 of 800 items is 0.125%, which the project's law makes 0.13%.

        The old code used round(present / total * 100, 2) on a float: 0.125 is
        exactly representable, and the built-in round is banker's rounding, so
        it produced 0.12.
        """
        checklist = tuple((f"item_{index}", f"بند {index}") for index in range(800))
        report = readiness(["item_0"], checklist=checklist)
        assert report["readiness_percent"] == "0.13"
        assert isinstance(report["readiness_percent"], str)

    def test_an_empty_checklist_is_a_zero_not_a_float(self) -> None:
        """F-03: no items is the decimal zero, not 0.0."""
        assert readiness(["x"], checklist=())["readiness_percent"] == "0"
