"""Known-answer tests for the three-way VAT reconciliation."""

from __future__ import annotations

from decimal import Decimal

import pytest

from omni.fiscal.vat import VatDoc, reconcile_three_way


def _ledger() -> list[VatDoc]:
    return [
        VatDoc("2026-01", net=Decimal("100000.00"), vat=Decimal("14000.00"), count=40),
        VatDoc("2026-02", net=Decimal("50000.00"), vat=Decimal("7000.00"), count=20),
    ]


def _return() -> list[VatDoc]:
    return [
        VatDoc("2026-01", net=Decimal("100000.00"), vat=Decimal("14000.00"), count=1),
        VatDoc("2026-02", net=Decimal("50000.00"), vat=Decimal("6950.00"), count=1),
    ]


def _invoices() -> list[VatDoc]:
    return [
        VatDoc("2026-01", net=Decimal("100000.00"), vat=Decimal("14000.00"), count=40),
        VatDoc("2026-02", net=Decimal("50000.00"), vat=Decimal("7000.00"), count=20),
    ]


class TestThreeWay:
    """Each disagreement becomes one numbered record with its own difference."""

    def test_known_answer(self) -> None:
        """February's return is 50 short, so two pairs disagree and January agrees."""
        report = reconcile_three_way(_ledger(), _return(), _invoices())
        assert report.is_reconciled is False
        assert len(report.periods) == 2
        assert len(report.mismatches) == 2

    def test_mismatch_numbers_and_differences(self) -> None:
        """The two mismatches are ledgers/return and return/invoices, 50.00 each way."""
        report = reconcile_three_way(_ledger(), _return(), _invoices())
        pairs = [
            (item.index, item.to_dict()["pair"], item.difference) for item in report.mismatches
        ]
        assert pairs == [
            (1, "دفاتر/إقرار", Decimal("50.00")),
            (2, "إقرار/فواتير", Decimal("-50.00")),
        ]
        assert [item.period for item in report.mismatches] == ["2026-02", "2026-02"]

    def test_clean_period_agrees(self) -> None:
        """January agrees on all three sources."""
        report = reconcile_three_way(_ledger(), _return(), _invoices())
        january = report.periods[0]
        assert january.period == "2026-01"
        assert january.agrees is True
        assert january.totals["دفاتر"] == Decimal("14000.00")

    def test_totals_are_per_source_not_netted(self) -> None:
        """Grand totals keep each source's own figure."""
        report = reconcile_three_way(_ledger(), _return(), _invoices())
        assert report.totals["دفاتر"] == Decimal("21000.00")
        assert report.totals["إقرار"] == Decimal("20950.00")
        assert report.totals["فواتير"] == Decimal("21000.00")

    def test_missing_period_is_a_full_amount_mismatch(self) -> None:
        """A month with no return is a mismatch of the whole amount, not zero."""
        filed = [VatDoc("2026-01", net=Decimal("100000.00"), vat=Decimal("14000.00"))]
        report = reconcile_three_way(_ledger(), filed, _invoices())
        february = [item for item in report.mismatches if item.period == "2026-02"]
        pairs = {item.to_dict()["pair"] for item in february}
        assert pairs == {"دفاتر/إقرار", "إقرار/فواتير"}
        assert [item.difference for item in february] == [Decimal("7000.00"), Decimal("-7000.00")]

    def test_tolerance_is_declared_and_applied(self) -> None:
        """A 50 gap inside a declared 50 tolerance counts as agreement."""
        report = reconcile_three_way(_ledger(), _return(), _invoices(), tolerance="50.00")
        assert report.is_reconciled is True
        assert report.mismatches == ()

    def test_one_piastre_is_a_mismatch_by_default(self) -> None:
        """With no tolerance, a piastre is reported."""
        filed = [
            VatDoc("2026-01", net=Decimal("100000.00"), vat=Decimal("14000.01")),
            VatDoc("2026-02", net=Decimal("50000.00"), vat=Decimal("7000.00")),
        ]
        report = reconcile_three_way(_ledger(), filed, _invoices())
        assert len(report.mismatches) == 2
        assert report.mismatches[0].difference == Decimal("-0.01")

    def test_to_dict_carries_numbers_as_strings(self) -> None:
        """The JSON-safe form keeps every amount exact as a string."""
        payload = reconcile_three_way(_ledger(), _return(), _invoices()).to_dict()
        assert payload["mismatch_count"] == 2
        assert payload["mismatches"][0]["difference"] == "50.00"
        assert payload["totals"]["إقرار"] == "20950.00"


class TestRefusals:
    """Bad inputs are refused rather than reconciled anyway."""

    def test_empty_input_is_refused(self) -> None:
        """No documents at all has no answer."""
        with pytest.raises(ValueError, match="no documents"):
            reconcile_three_way([], [], [])

    def test_negative_tolerance_is_refused(self) -> None:
        """A negative tolerance is refused."""
        with pytest.raises(ValueError, match="cannot be negative"):
            reconcile_three_way(_ledger(), _return(), _invoices(), tolerance="-1")
