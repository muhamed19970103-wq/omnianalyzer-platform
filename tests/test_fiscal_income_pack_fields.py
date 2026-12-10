"""The income pack's numbers must be fields, and its dates must say where they come from.

Batch 35 follow-up. On the batch-35 tree the Article 3 IPO incentive carried the
20% free float, the 10 billion alternative and the three-year duration only in
an Arabic note, and the pack's effective date had no recorded basis.
"""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACK = ROOT / "src/omni/fiscal/data/eg-income-2026.json"


def _pack() -> dict:
    return json.loads(PACK.read_text(encoding="utf-8"))


def _threshold(kind: str) -> dict:
    for item in _pack()["thresholds"]:
        if item["kind"] == kind:
            return item
    raise AssertionError(f"no threshold {kind}")


def test_the_ipo_incentive_numbers_are_fields_not_prose() -> None:
    assert _threshold("ipo_min_offered_share_pct")["value"] == "20"
    assert _threshold("ipo_min_offered_value_egp")["value"] == "10000000000"
    assert _threshold("ipo_incentive_years")["value"] == "3"


def test_every_ipo_field_cites_the_article_it_came_from() -> None:
    for kind in ("ipo_min_offered_share_pct", "ipo_min_offered_value_egp", "ipo_incentive_years"):
        item = _threshold(kind)
        assert item["source_id"] == "eg-income-tax-law-151-2026"
        assert "المادة الثالثة" in item["citation"]
        assert item["from"] == "2026-07-29"


def test_the_share_threshold_is_a_percentage_not_a_fraction() -> None:
    assert _threshold("ipo_min_offered_share_pct")["value"] == "20"
    assert "مئوية" in _threshold("ipo_min_offered_share_pct")["note_ar"]


def test_the_effective_date_records_its_basis() -> None:
    pack = _pack()
    assert pack["effective_from"] == "2026-07-29"
    assert "المادة السابعة" in pack["effective_basis_ar"]
    assert "2026-07-28" in pack["effective_basis_ar"]
    assert pack["effective_source_id"] == "eg-income-tax-law-151-2026"
