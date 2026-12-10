"""Three-way match and aging, with known answers."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from omni.assurance.aging import OpenItem, age, bucket_name
from omni.assurance.threeway import InvoiceLine, PoLine, ReceiptLine, match


class TestThreeWay:
    """Each exception fires on the document that causes it."""

    def test_a_clean_match_passes(self) -> None:
        """Order, receipt and invoice agree on quantity and price."""
        report = match(
            [PoLine("PO1", "A", Decimal("10"), Decimal("100"))],
            [ReceiptLine("PO1", "A", Decimal("10"))],
            [InvoiceLine("PO1", "A", Decimal("10"), Decimal("100"), "INV1")],
        )
        assert report.matched == 1
        assert report.exceptions == ()

    def test_an_invoice_without_a_receipt_is_an_exception(self) -> None:
        """Nothing was received, so nothing should be payable."""
        report = match(
            [PoLine("PO1", "A", Decimal("10"), Decimal("100"))],
            [],
            [InvoiceLine("PO1", "A", Decimal("10"), Decimal("100"), "INV1")],
        )
        assert report.by_code()["no_receipt"] == 1

    def test_a_receipt_without_an_invoice_is_an_exception(self) -> None:
        """Goods arrived and the liability was never recorded."""
        report = match(
            [PoLine("PO1", "A", Decimal("10"), Decimal("100"))],
            [ReceiptLine("PO1", "A", Decimal("10"))],
            [],
        )
        assert report.by_code()["no_invoice"] == 1

    def test_a_price_outside_tolerance_is_named(self) -> None:
        """105 against 100 is beyond the one per cent default."""
        report = match(
            [PoLine("PO1", "A", Decimal("10"), Decimal("100"))],
            [ReceiptLine("PO1", "A", Decimal("10"))],
            [InvoiceLine("PO1", "A", Decimal("10"), Decimal("105"), "INV1")],
        )
        assert report.by_code()["price_mismatch"] == 1
        assert "105" in report.exceptions[0].reason

    def test_a_price_inside_tolerance_passes(self) -> None:
        """100.50 is within one per cent of 100."""
        report = match(
            [PoLine("PO1", "A", Decimal("10"), Decimal("100"))],
            [ReceiptLine("PO1", "A", Decimal("10"))],
            [InvoiceLine("PO1", "A", Decimal("10"), Decimal("100.50"), "INV1")],
        )
        assert report.exceptions == ()

    def test_over_receipt_is_measured(self) -> None:
        """Twelve received against ten ordered is beyond the two per cent band."""
        report = match(
            [PoLine("PO1", "A", Decimal("10"), Decimal("100"))],
            [ReceiptLine("PO1", "A", Decimal("12"))],
            [InvoiceLine("PO1", "A", Decimal("10"), Decimal("100"), "INV1")],
        )
        assert report.by_code()["over_receipt"] == 1

    def test_over_invoicing_is_measured(self) -> None:
        """Invoicing more than was received is an exception."""
        report = match(
            [PoLine("PO1", "A", Decimal("10"), Decimal("100"))],
            [ReceiptLine("PO1", "A", Decimal("10"))],
            [InvoiceLine("PO1", "A", Decimal("12"), Decimal("100"), "INV1")],
        )
        assert report.by_code()["over_invoiced"] == 1

    def test_an_invoice_for_an_unordered_line_is_an_exception(self) -> None:
        """A line that was never ordered has no three-way match at all."""
        report = match(
            [PoLine("PO1", "A", Decimal("10"), Decimal("100"))],
            [ReceiptLine("PO1", "A", Decimal("10"))],
            [InvoiceLine("PO1", "B", Decimal("1"), Decimal("50"), "INV9")],
        )
        assert report.by_code()["no_order"] == 1

    def test_the_report_is_json_ready(self) -> None:
        """Counts and exceptions come out together."""
        payload = match([], [], []).to_dict()
        assert payload == {"matched": 0, "counts": {}, "exceptions": []}


class TestAging:
    """Aging buckets by age in days, as of a stated date."""

    def test_items_land_in_the_right_bucket(self) -> None:
        """Ten days, forty days and a hundred days land in three buckets."""
        items = [
            OpenItem("مورد أ", "D1", date(2026, 1, 1), Decimal("100")),
            OpenItem("مورد أ", "D2", date(2025, 11, 22), Decimal("200")),
            OpenItem("مورد ب", "D3", date(2025, 9, 23), Decimal("300")),
        ]
        report = age(items, as_of=date(2026, 1, 11))
        assert report.buckets["0-30"] == Decimal("100")
        assert report.buckets["30-60"] == Decimal("200")
        assert report.buckets["90+"] == Decimal("300")

    def test_totals_are_decimals(self) -> None:
        """0.1 + 0.2 is 0.3 exactly in the bucket total."""
        items = [
            OpenItem("مورد", "D1", date(2026, 1, 1), Decimal("0.1")),
            OpenItem("مورد", "D2", date(2026, 1, 2), Decimal("0.2")),
        ]
        report = age(items, as_of=date(2026, 1, 11))
        assert report.buckets["0-30"] == Decimal("0.3")

    def test_per_party_totals_are_kept(self) -> None:
        """Each party gets its own row."""
        items = [
            OpenItem("أ", "D1", date(2026, 1, 1), Decimal("100")),
            OpenItem("ب", "D2", date(2026, 1, 2), Decimal("50")),
        ]
        report = age(items, as_of=date(2026, 1, 11))
        assert report.by_party["أ"]["0-30"] == Decimal("100")
        assert report.by_party["ب"]["0-30"] == Decimal("50")

    def test_a_future_dated_item_is_counted_not_dropped(self) -> None:
        """A document dated after the as-of date is reported as future."""
        items = [OpenItem("أ", "D1", date(2026, 2, 1), Decimal("100"))]
        report = age(items, as_of=date(2026, 1, 11))
        assert report.future_dated == 1
        assert report.buckets["future"] == Decimal("100")

    def test_custom_bounds_are_used(self) -> None:
        """The buckets follow the caller's cuts."""
        items = [OpenItem("أ", "D1", date(2026, 1, 1), Decimal("100"))]
        report = age(items, as_of=date(2026, 1, 11), bounds=(15, 45))
        assert report.buckets["0-15"] == Decimal("100")

    def test_bounds_must_increase(self) -> None:
        """Unordered bounds would make the buckets meaningless."""
        with pytest.raises(ValueError, match="strictly increasing"):
            age([], as_of=date(2026, 1, 1), bounds=(30, 30))

    def test_the_bucket_label_is_the_boundary_it_crosses(self) -> None:
        """A 29-day item is in 0-30 and a 30-day item is in 30-60."""
        assert bucket_name(29, (30, 60, 90)) == "0-30"
        assert bucket_name(30, (30, 60, 90)) == "30-60"
        assert bucket_name(200, (30, 60, 90)) == "90+"
