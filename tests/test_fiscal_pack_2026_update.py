"""The 2026.2.0 packs: the amended VAT text, and the sourced withholding table."""

from __future__ import annotations

import json
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from omni.fiscal.packs import RulePack, load_pack
from omni.fiscal.withholding import UNVERIFIED, WithholdingRule, compute, load_rules

VAT = Path("config/packs/eg-vat-2026.json")
WHT = Path("config/packs/eg-wht-2026.json")
AMENDMENT_DAY = date(2026, 7, 29)
DAY_BEFORE = date(2026, 7, 28)

EXPECTED_RATES = {
    "contracting_and_supplies": "0.01",
    "purchases": "0.01",
    "services": "0.03",
    "cooperative_transport_members": "0.01",
    "agency_and_brokerage": "0.05",
    "tobacco_fertilizer_cement_grants": "0.05",
    "petroleum_telecom_etc_discounts": "0.02",
    "export_support_fund": "0.02",
}


@pytest.fixture(scope="module")
def vat() -> RulePack:
    """The shipped VAT pack."""
    return load_pack(VAT)


@pytest.fixture(scope="module")
def wht() -> RulePack:
    """The shipped withholding pack."""
    return load_pack(WHT)


@pytest.fixture(scope="module")
def wht_rules() -> dict[str, WithholdingRule]:
    """The withholding table read from the pack file, as the engine reads it."""
    raw = json.loads(WHT.read_text(encoding="utf-8"))
    return load_rules(raw["withholding_rules"])


class TestVatAmendment:
    """The new text takes over on 2026-07-29 without moving a single rate."""

    def test_version_is_bumped(self, vat: RulePack) -> None:
        """The amendment is a new version, and the old one stays on disk."""
        assert vat.version == "2026.2.7"

    def test_the_day_before_still_cites_the_2016_law(self, vat: RulePack) -> None:
        """2026-07-28 is the last day of the old text."""
        assert vat.rate_on("standard", DAY_BEFORE).source_id == "eg-vat-law-67-2016"

    def test_the_amendment_day_cites_the_2026_law(self, vat: RulePack) -> None:
        """From 2026-07-29 the operative text is law 149 of 2026."""
        assert vat.rate_on("standard", AMENDMENT_DAY).source_id == "eg-vat-law-149-2026"

    def test_no_rate_moved(self, vat: RulePack) -> None:
        """14, 13, 5 and 0 stay as they were."""
        assert vat.rate_on("standard", DAY_BEFORE).rate == Decimal("0.14")
        assert vat.rate_on("standard", AMENDMENT_DAY).rate == Decimal("0.14")
        assert vat.rate_on("standard", date(2017, 6, 30)).rate == Decimal("0.13")
        assert vat.rate_on("machinery", date(2016, 9, 7)).rate == Decimal("0.05")
        assert vat.rate_on("machinery", date(2026, 12, 8)).rate == Decimal("0.05")
        assert vat.rate_on("zero_export", date(2026, 12, 8)).rate == Decimal("0.00")

    def test_the_scope_of_five_percent_now_names_medical_devices(self, vat: RulePack) -> None:
        """The note carries the widened scope, which is the real change."""
        assert "الأجهزة الطبية" in vat.rate_on("machinery", date(2026, 12, 8)).note_ar

    def test_every_day_has_exactly_one_rate(self, vat: RulePack) -> None:
        """A gap or an overlap would make rate_on refuse."""
        for day in (
            date(2016, 9, 7),
            date(2017, 6, 30),
            date(2017, 7, 1),
            DAY_BEFORE,
            AMENDMENT_DAY,
            date(2026, 12, 8),
        ):
            assert vat.rate_on("standard", day).covers(day)
            assert vat.rate_on("machinery", day).covers(day)

    def test_the_suspension_rule_is_declared(self, vat: RulePack) -> None:
        """Article 28 bis is a rule, not a footnote."""
        rule = next(item for item in vat.rules if item["rule_id"] == "eg-vat-28bis-suspension")
        assert rule["source_id"] == "eg-vat-law-149-2026"
        assert "ثلاث سنوات" in rule["statement_ar"]

    def test_the_amendment_source_carries_its_hash(self, vat: RulePack) -> None:
        """A source without a document hash is refused at load, so it is here."""
        source = vat.source("eg-vat-law-149-2026")
        assert source["document_sha256"].startswith("30730fb8")
        assert source["fetched_at"] == "2026-12-08"

    def test_the_executive_regulations_are_declared_unverified(self, vat: RulePack) -> None:
        """Article 28 bis refers the procedure to regulations we do not hold."""
        items = [item for item in vat.unsourced_items if "149" in item["item_ar"]]
        assert items
        assert items[0]["status"] == "لم يُختبر"


class TestWithholdingTable:
    """Decree 405 of 2018, read from the gazette image, marked for review."""

    def test_version_is_bumped(self, wht: RulePack) -> None:
        """The table arrives as a new version, not a silent edit."""
        assert wht.version == "2026.2.4"

    def test_rates_match_the_decree(self, wht_rules: dict[str, WithholdingRule]) -> None:
        """Eight payment types, each with the printed percentage."""
        assert set(wht_rules) == set(EXPECTED_RATES)
        for payment_type, rate in EXPECTED_RATES.items():
            assert wht_rules[payment_type].rate == Decimal(rate)

    def test_every_rule_cites_a_source_the_pack_carries(self, wht: RulePack) -> None:
        """A rate citing an absent source would be a guess."""
        raw = json.loads(WHT.read_text(encoding="utf-8"))
        for entry in raw["withholding_rules"]:
            assert entry["source_id"] in wht.sources

    def test_nothing_is_marked_verified_yet(self, wht_rules: dict[str, WithholdingRule]) -> None:
        """The numbers came from a secondary image, so the marker stands."""
        for rule in wht_rules.values():
            assert rule.verified is False
            assert rule.status_ar.startswith(UNVERIFIED)

    def test_compute_uses_the_table(self, wht_rules: dict[str, WithholdingRule]) -> None:
        """Three percent of ten thousand is three hundred."""
        assert compute("10000", wht_rules["services"]) == Decimal("300.00")
        assert compute("10000", wht_rules["contracting_and_supplies"]) == Decimal("100.00")

    def test_the_official_file_is_declared_missing(self, wht: RulePack) -> None:
        """The login page is recorded so nobody repeats the attempt."""
        items = [item for item in wht.unsourced_items if "405" in item["item_ar"]]
        assert items
        assert items[0]["status"] == "لم يُختبر"
        assert "310,019" in items[0]["reason_ar"]

    def test_the_review_marker_survives_to_the_pack_record(self, wht: RulePack) -> None:
        """A reader of the pack sees the numbers are pending confirmation."""
        items = [item for item in wht.unsourced_items if item["status"] == "بانتظار تأكيد المراجع"]
        assert items


def test_the_corrigendum_release_changed_wording_only() -> None:
    """eg-vat 2026.2.1 rewrote the corrigendum note; no rate, rule or threshold moved."""
    root = Path(__file__).resolve().parents[1]
    old = json.loads((root / "config/packs/eg-vat-2026.2.0.json").read_text(encoding="utf-8"))
    new = json.loads((root / "config/packs/eg-vat-2026.2.1.json").read_text(encoding="utf-8"))
    assert (old["pack_id"], old["version"]) == ("eg-vat", "2026.2.0")
    assert new["version"] == "2026.2.1"
    assert new["rates"] == old["rates"]
    assert new["rules"] == old["rules"]
    assert new["thresholds"] == old["thresholds"]
    assert new["effective_from"] == old["effective_from"]


def test_the_page_number_release_changed_no_number() -> None:
    """eg-vat 2026.2.2 moves one citation from page 13 to page 14 and nothing else.

    The registration threshold sits on printed page 14 of 43; the pack cited 13.
    The value, the window and every rate stay byte-identical.
    """
    root = Path(__file__).resolve().parents[1]
    old = json.loads((root / "config/packs/eg-vat-2026.2.1.json").read_text(encoding="utf-8"))
    new = json.loads((root / "config/packs/eg-vat-2026.2.2.json").read_text(encoding="utf-8"))
    assert (old["version"], new["version"]) == ("2026.2.1", "2026.2.2")
    assert new["rates"] == old["rates"]
    assert new["effective_from"] == old["effective_from"] == "2017-07-01"
    # the only change is the cited page, in the rules and the thresholds alike
    for key in ("rules", "thresholds"):
        assert json.dumps(new[key], ensure_ascii=False).replace(
            "page 14 of 43", "page 13 of 43"
        ) == json.dumps(old[key], ensure_ascii=False)
    assert "page 13 of 43" not in json.dumps(new, ensure_ascii=False)
    for new_t, old_t in zip(new["thresholds"], old["thresholds"], strict=True):
        assert new_t["value"] == old_t["value"]
        assert new_t["citation"] == old_t["citation"].replace("page 13 of 43", "page 14 of 43")


def test_the_corrigendum_note_names_every_law_it_covers() -> None:
    """The note is written from the corrigendum's own rows, not from memory."""
    root = Path(__file__).resolve().parents[1]
    pack = json.loads((root / "config/packs/eg-vat-2026.json").read_text(encoding="utf-8"))
    source = next(s for s in pack["sources"] if s["id"] == "eg-vat-149-2026-corrigendum")
    note = source["note_ar"]
    for marker in ("149", "150", "151", "28 مكررًا", "37 مكررًا", "2026-08-08"):
        assert marker in note, marker
    assert "2023" in note
    assert "2022" in note


def test_the_verification_release_changed_no_number() -> None:
    """eg-vat 2026.2.3 only marks the registration threshold as checked.

    The value 500,000 was read back out of the stored official text (Article 16,
    printed page 14 of 43), so the threshold carries ``verified: true``. Nothing
    else in the pack moves.
    """
    root = Path(__file__).resolve().parents[1]
    old = json.loads((root / "config/packs/eg-vat-2026.2.2.json").read_text(encoding="utf-8"))
    new = json.loads((root / "config/packs/eg-vat-2026.2.3.json").read_text(encoding="utf-8"))
    assert (old["version"], new["version"]) == ("2026.2.2", "2026.2.3")
    assert new["rates"] == old["rates"]
    assert new["rules"] == old["rules"]
    for new_t, old_t in zip(new["thresholds"], old["thresholds"], strict=True):
        assert new_t["value"] == old_t["value"]
        assert new_t["citation"] == old_t["citation"]
        assert new_t["verified"] is True
        assert "verified" not in old_t
