"""VAT items charged a fixed amount per unit, and the refusals around them.

Batch 41. On the batch-40 tree the pack had no shape for a fixed amount per
unit, so the natural gas row (20 EGP per thousand cubic feet) could only be
recorded as an open item, and a percentage path would have returned the general
14% for it while looking like it computed something.
"""

from __future__ import annotations

import json
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from omni.fiscal.specific import (
    SpecificError,
    charge,
    load_repealed_rows,
    load_specific_rates,
    vat_on,
)

ROOT = Path(__file__).resolve().parents[1]
PACK = ROOT / "config/packs/eg-vat-2026.json"
IN_FORCE = date(2026, 7, 29)


def _pack() -> dict:
    return json.loads(PACK.read_text(encoding="utf-8"))


def _specific() -> dict:
    return load_specific_rates(_pack()["specific_rates"])


def test_the_natural_gas_row_is_charged_per_thousand_cubic_feet() -> None:
    gas = _specific()["natural_gas"]
    assert gas.amount == Decimal("20")
    assert gas.unit_ar == "ألف قدم مكعب"
    assert gas.currency == "EGP"
    assert vat_on("natural_gas", specific_rates=_specific(), quantity="2") == Decimal("40.00")
    assert vat_on("natural_gas", specific_rates=_specific(), quantity="2", on=IN_FORCE) == Decimal(
        "40.00"
    )


def test_the_natural_gas_item_cites_the_article_and_row() -> None:
    pack = _pack()
    entry = pack["specific_rates"][0]
    assert entry["schedule_row"] == "17"
    assert "المادة الثالثة" in entry["citation"]
    assert "149" in entry["citation"]
    assert entry["source_id"] == "eg-vat-law-149-2026"
    assert entry["verified"] is True


def test_a_specific_item_with_no_unit_is_refused_at_load() -> None:
    with pytest.raises(SpecificError, match="no unit_ar"):
        load_specific_rates(
            [
                {
                    "kind": "natural_gas",
                    "amount": "20",
                    "source_id": "s",
                    "citation": "c",
                }
            ]
        )


def test_a_percentage_cannot_be_applied_to_a_specific_item() -> None:
    with pytest.raises(SpecificError, match="cannot be applied"):
        vat_on(
            "natural_gas",
            specific_rates=_specific(),
            amount="1000",
            percentage_rate=Decimal("0.14"),
        )


def test_a_specific_item_before_its_window_is_refused() -> None:
    with pytest.raises(SpecificError, match="not in force"):
        charge("1", _specific()["natural_gas"], on=date(2026, 7, 28))


def test_an_unknown_kind_is_refused_with_the_known_specific_items() -> None:
    with pytest.raises(SpecificError) as excinfo:
        vat_on("tobacco", specific_rates=_specific(), amount="100")
    assert "natural_gas" in str(excinfo.value)


def test_a_percentage_item_still_computes_from_the_value() -> None:
    assert vat_on(
        "standard", specific_rates=_specific(), amount="1000", percentage_rate=Decimal("0.14")
    ) == Decimal("140.00")


def test_the_repealed_rows_are_recorded_with_their_article() -> None:
    rows = load_repealed_rows(_pack()["repealed_schedule_rows"])
    assert set(rows) == {"8", "10"}
    for row in rows.values():
        assert row["status"] == "repealed"
        assert "المادة الرابعة" in row["citation"]
        assert row["from"] == "2026-07-29"


def test_the_natural_gas_open_item_is_closed() -> None:
    """Once the item is chargeable, it is no longer listed as a gap."""
    items = [item["item_ar"] for item in _pack()["unsourced_items"]]
    assert not any("الغاز" in item or "المقطوعة" in item for item in items)
