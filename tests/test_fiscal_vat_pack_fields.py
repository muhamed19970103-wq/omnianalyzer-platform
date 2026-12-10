"""The VAT pack's durations must be fields, and its citations must point at the page.

Batch 38 follow-up. On the batch-37 tree the thirty-day registration filing
period, the one-year suspension, its three-year ceiling and the five-year
disposal ban lived in Arabic notes and rule statements only, so nothing could
read them.
"""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACK = ROOT / "config/packs/eg-vat-2026.json"


def _pack() -> dict:
    return json.loads(PACK.read_text(encoding="utf-8"))


def _threshold(kind: str) -> dict:
    for item in _pack()["thresholds"]:
        if item["kind"] == kind:
            return item
    raise AssertionError(f"no threshold {kind}")


def test_the_registration_filing_period_is_a_field() -> None:
    item = _threshold("registration_filing_days")
    assert item["value"] == "30"
    assert item["source_id"] == "eg-vat-law-67-2016"
    assert "thirty (30) days" in item["citation"]
    assert item["verified"] is True


def test_the_suspension_durations_are_fields() -> None:
    assert _threshold("suspension_years")["value"] == "1"
    assert _threshold("suspension_max_total_years")["value"] == "3"
    assert _threshold("suspension_disposal_ban_years")["value"] == "5"
    for kind in ("suspension_years", "suspension_max_total_years", "suspension_disposal_ban_years"):
        item = _threshold(kind)
        assert item["source_id"] == "eg-vat-law-149-2026"
        assert "المادة 28 مكررًا" in item["citation"]
        assert item["from"] == "2026-07-29"


def test_the_registration_threshold_cites_the_printed_page_it_sits_on() -> None:
    """Article 16 starts on PDF page 15, whose footer reads "Page 14 of 43"."""
    item = _threshold("registration_egp")
    assert item["value"] == "500000"
    assert item["citation"].endswith("page 14 of 43")
    assert item["verified"] is True


def test_the_registration_lookback_period_is_a_field() -> None:
    """The stricter note scan found "خلال 12 شهرًا" sitting in a rule statement."""
    item = _threshold("registration_lookback_months")
    assert item["value"] == "12"
    assert item["source_id"] == "eg-vat-law-67-2016"
    assert "preceding 12 months" in item["citation"]
    assert item["verified"] is True


def test_the_specific_amount_natural_gas_row_is_recorded_as_an_open_item() -> None:
    """Law 149/2026 added row 17 at 20 EGP per thousand cubic feet; the pack has no shape for it."""
    items = [
        item for item in _pack()["unsourced_items"] if item["item_ar"].startswith("بنود جدول السلع")
    ]
    assert len(items) == 1
    item = items[0]
    assert "20" in item["reason_ar"]
    assert "ألف قدم مكعب" in item["reason_ar"]
    assert "149" in item["reason_ar"]
    assert item["status"].startswith("مفتوح")
