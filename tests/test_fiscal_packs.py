"""Rule-pack tests: a pack loads only when it can name its source and its window."""

from __future__ import annotations

import json
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from omni.fiscal.packs import PackError, load_pack, rate_on

PACK = Path("config/packs/eg-vat-2026.json")


@pytest.fixture
def pack_raw() -> dict:
    """The shipped Egyptian pack as a mutable dict."""
    return json.loads(PACK.read_text(encoding="utf-8"))


def _write(tmp_path: Path, raw: dict) -> Path:
    path = tmp_path / "pack.json"
    path.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
    return path


class TestShippedPack:
    """The Egyptian pack says what the law says, with the law attached."""

    def test_loads(self) -> None:
        """The shipped pack loads and is flagged for professional review."""
        pack = load_pack(PACK)
        assert pack.pack_id == "eg-vat"
        assert pack.jurisdiction == "EG"
        assert pack.review_required is True
        assert pack.to_dict()["review_flag"] == "تحتاج مراجعة مهني"

    def test_standard_rate_is_14_percent(self) -> None:
        """From 2017-07-01 the standard rate is 0.14, per Article (3)."""
        pack = load_pack(PACK)
        rate = pack.rate_on("standard", date(2026, 6, 30))
        assert rate.rate == Decimal("0.14")
        assert rate.citation == "ARTICLE (3)"

    def test_old_rate_is_13_percent(self) -> None:
        """Before 2017-07-01 the standard rate is 0.13, kept for old periods."""
        pack = load_pack(PACK)
        assert rate_on(pack, "standard", date(2017, 6, 30)) == Decimal("0.13")
        assert rate_on(pack, "standard", date(2017, 7, 1)) == Decimal("0.14")

    def test_machinery_rate(self) -> None:
        """Machines and equipment used in production are 5%."""
        pack = load_pack(PACK)
        assert rate_on(pack, "machinery", date(2026, 1, 1)) == Decimal("0.05")

    def test_every_rate_cites_a_carried_source(self) -> None:
        """No rate points at a source the pack does not include."""
        pack = load_pack(PACK)
        for rate in pack.rates:
            assert rate.source_id in pack.sources

    def test_sources_carry_hash_and_date(self) -> None:
        """Every source has a document hash and a fetch date."""
        pack = load_pack(PACK)
        for source in pack.sources.values():
            assert len(str(source["document_sha256"])) == 64
            assert str(source["fetched_at"]) == "2026-12-08"

    def test_unsourced_items_are_declared(self) -> None:
        """What the pack cannot source is declared as untested, not left out."""
        pack = load_pack(PACK)
        statuses = {item["status"] for item in pack.unsourced_items}
        # A gap is either untested or declared open with its reason; never silent.
        assert all(status == "لم يُختبر" or status.startswith("مفتوح") for status in statuses), (
            statuses
        )
        assert any("الخصم والإضافة" in item["item_ar"] for item in pack.unsourced_items)


class TestRefusals:
    """A pack that cannot stand behind its numbers is refused."""

    def test_review_flag_is_required(self, tmp_path: Path, pack_raw: dict) -> None:
        """A pack that does not declare review is refused."""
        pack_raw["review_required"] = False
        with pytest.raises(PackError, match="review_required"):
            load_pack(_write(tmp_path, pack_raw))

    def test_source_without_hash_is_refused(self, tmp_path: Path, pack_raw: dict) -> None:
        """A source with no document hash cannot prove what was read."""
        del pack_raw["sources"][0]["document_sha256"]
        with pytest.raises(PackError, match="document_sha256"):
            load_pack(_write(tmp_path, pack_raw))

    def test_rate_outside_zero_one_is_refused(self, tmp_path: Path, pack_raw: dict) -> None:
        """A rate of 14 instead of 0.14 is a unit error and is refused."""
        pack_raw["rates"][0]["rate"] = "14"
        with pytest.raises(PackError, match="outside 0 to 1"):
            load_pack(_write(tmp_path, pack_raw))

    def test_rate_citing_unknown_source_is_refused(self, tmp_path: Path, pack_raw: dict) -> None:
        """A rate whose source is not carried is refused."""
        pack_raw["rates"][0]["source_id"] = "nowhere"
        with pytest.raises(PackError, match="unknown source"):
            load_pack(_write(tmp_path, pack_raw))

    def test_rule_citing_unknown_source_is_refused(self, tmp_path: Path, pack_raw: dict) -> None:
        """A rule whose source is not carried is refused."""
        pack_raw["rules"][0]["source_id"] = "nowhere"
        with pytest.raises(PackError, match="unknown source"):
            load_pack(_write(tmp_path, pack_raw))

    def test_bad_version_is_refused(self, tmp_path: Path, pack_raw: dict) -> None:
        """A version that is not major.minor.patch is refused."""
        pack_raw["version"] = "2026.1"
        with pytest.raises(PackError, match=r"major\.minor\.patch"):
            load_pack(_write(tmp_path, pack_raw))

    def test_end_before_start_is_refused(self, tmp_path: Path, pack_raw: dict) -> None:
        """A rate window that ends before it starts is refused."""
        pack_raw["rates"][1]["to"] = "2016-01-01"
        with pytest.raises(PackError, match="ends before it starts"):
            load_pack(_write(tmp_path, pack_raw))


class TestWindowLookup:
    """A day with no rate, or two rates, is refused rather than guessed."""

    def test_gap_is_refused(self) -> None:
        """A date before every rate window has no answer."""
        pack = load_pack(PACK)
        with pytest.raises(PackError, match="no 'standard' rate"):
            pack.rate_on("standard", date(2016, 1, 1))

    def test_overlap_is_refused(self, tmp_path: Path, pack_raw: dict) -> None:
        """Two standard rates covering one day is a pack defect, not a choice."""
        pack_raw["rates"].append(
            {
                "kind": "standard",
                "rate": "0.15",
                "from": "2026-01-01",
                "to": None,
                "source_id": "eg-vat-law-67-2016",
                "citation": "test",
            }
        )
        pack = load_pack(_write(tmp_path, pack_raw))
        with pytest.raises(PackError, match="2 'standard' rates"):
            pack.rate_on("standard", date(2026, 5, 1))


WHT = Path("config/packs/eg-wht-2026.json")


class TestWithholdingPack:
    """The withholding pack states the law's own numbers and marks the rest untested."""

    def test_loads_with_source(self) -> None:
        """The pack loads, is flagged for review, and carries the law's hash."""
        pack = load_pack(WHT)
        assert pack.pack_id == "eg-wht"
        assert pack.review_required is True
        source = pack.source("eg-income-tax-law-91-2005")
        assert str(source["document_sha256"]).startswith("72becc61")
        assert str(source["fetched_at"]) == "2026-12-08"

    def test_non_commercial_rate_is_five_percent(self) -> None:
        """Article (70) states 5% on amounts over 100 LE for non-commercial professions."""
        pack = load_pack(WHT)
        rate = pack.rate_on("non_commercial_professions", date(2026, 6, 30))
        assert rate.rate == Decimal("0.05")
        assert rate.citation == "Article (70)"

    def test_commercial_rate_is_a_ceiling_only(self) -> None:
        """Article (59) gives a 5% ceiling set by ministerial decree, not a rate.

        Since 2026.2.1 the pack keeps it out of ``rates`` entirely, so nothing can
        show 5% as a withholding rate: it lives in ``ceilings`` as a maximum.
        """
        raw = json.loads(WHT.read_text(encoding="utf-8"))
        assert [r["kind"] for r in raw["rates"]] == ["non_commercial_professions"]
        ceilings = [c for c in raw["ceilings"] if c["kind"] == "commercial_ceiling"]
        assert len(ceilings) == 1
        assert ceilings[0]["max_rate"] == "0.05"
        assert "سقف" in ceilings[0]["note_ar"]
        assert "قرار وزاري" in ceilings[0]["note_ar"]

    def test_actual_commercial_rates_are_declared_untested(self) -> None:
        """The pack says out loud that the real percentages are not verified.

        Version 2026.2.0 added the decree 405 of 2018 table, read from a gazette
        image rather than the official file, so one item now reads
        «بانتظار تأكيد المراجع». Neither marker claims a verified number.
        """
        pack = load_pack(WHT)
        items = {item["item_ar"]: item for item in pack.unsourced_items}
        assert any("النسب الفعلية" in key for key in items)
        assert all(
            item["status"] in {"لم يُختبر", "بانتظار تأكيد المراجع"} for item in items.values()
        )


class TestRegistrationThreshold:
    """The registration threshold is sourced from the article that states it."""

    def test_threshold_value_and_citation(self) -> None:
        """The VAT pack carries 500,000 EGP cited to ARTICLE (16), page 14 of 43."""
        raw = json.loads(PACK.read_text(encoding="utf-8"))
        entry = next(item for item in raw["thresholds"] if item["kind"] == "registration_egp")
        assert entry["value"] == "500000"
        assert entry["citation"] == "ARTICLE (16), page 14 of 43"
        assert "قرار وزاري" in entry["note_ar"]

    def test_threshold_is_not_a_rate(self) -> None:
        """The threshold lives in thresholds, not rates, so the 0-1 rate check stays strict."""
        raw = json.loads(PACK.read_text(encoding="utf-8"))
        assert all(item["kind"] != "registration_egp" for item in raw["rates"])
