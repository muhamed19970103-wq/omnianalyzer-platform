"""Tests for transfer-pricing data prep and audit-file readiness."""

from __future__ import annotations

import pytest

from omni.fiscal.auditfile import DEFAULT_CHECKLIST, readiness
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
        assert report["readiness_percent"] == 100.0
        assert report["is_ready"] is True

    def test_missing_items_are_named(self) -> None:
        """Two missing items out of twelve give 83.33% and are named."""
        present = [key for key, _ in DEFAULT_CHECKLIST][:-2]
        report = readiness(present)
        assert report["missing_count"] == 2
        assert report["readiness_percent"] == 83.33
        assert report["is_ready"] is False

    def test_unknown_item_is_reported_not_counted(self) -> None:
        """An unknown key is listed as unknown and does not add to the score."""
        report = readiness(["trial_balance", "something_else"])
        assert report["unknown_items"] == ["something_else"]
        assert report["present_count"] == 1
