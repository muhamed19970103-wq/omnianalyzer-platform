"""Article 8 brackets and the corporate rate, both from stored official text."""

from __future__ import annotations

import json
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from omni.fiscal.brackets import (
    PROVISIONAL_LABEL_AR,
    BracketsError,
    corporate_tax,
    load_brackets_pack,
    natural_person_tax,
    provisional_banner_ar,
)
from omni.fiscal.brackets import (
    _refuse_if_final as refuse_if_final,
)
from omni.fiscal.money import MoneyError
from omni.fiscal.sourcecheck import check_sources, failures

ROOT = Path(__file__).resolve().parents[1]
PACK = ROOT / "src/omni/fiscal/data/eg-income-91-2005.json"
FY2024 = date(2024, 12, 31)


def test_pack_loads_with_sources_and_open_items() -> None:
    pack = load_brackets_pack()
    assert pack.review_required
    assert pack.unsourced_items, "the open items must stay declared"
    checks = check_sources(pack, ROOT)
    assert checks
    assert failures(checks) == []


@pytest.mark.parametrize(
    ("income", "tax"),
    [
        ("50000", "1000.00"),
        ("100000", "9750.00"),
        ("600000", "124750.00"),
        ("650000", "141250.00"),
        ("750000", "169000.00"),
        ("850000", "197500.00"),
        ("1000000", "240000.00"),
        ("1500000", "382500.00"),
    ],
)
def test_natural_person_tax_matches_the_gazette_table(income: str, tax: str) -> None:
    result = natural_person_tax(income, period_end=FY2024)
    assert Decimal(result["tax"]) == Decimal(tax)


def test_income_is_rounded_down_to_the_nearest_ten_pounds_first() -> None:
    result = natural_person_tax("50009", period_end=FY2024)
    assert result["base"] == "50000"
    assert Decimal(result["tax"]) == Decimal("1000.00")


def test_a_step_over_six_hundred_thousand_drops_the_lowest_band() -> None:
    below = Decimal(natural_person_tax("600000", period_end=FY2024)["tax"])
    above = natural_person_tax("600010", period_end=FY2024)
    assert above["schedule"] == "s700"
    assert Decimal(above["tax"]) - below == Decimal("4002.50")


def test_a_pound_over_a_step_can_round_back_under_it() -> None:
    assert natural_person_tax("600001", period_end=FY2024)["schedule"] == "s600"


def test_the_slices_add_up_to_the_tax() -> None:
    result = natural_person_tax("1500000", period_end=FY2024)
    assert sum(Decimal(piece["tax"]) for piece in result["slices"]) == Decimal(result["tax"])


def test_a_period_before_the_table_is_refused() -> None:
    with pytest.raises(BracketsError, match="2024-12-31"):
        natural_person_tax("100000", period_end=date(2024, 6, 30))


def test_negative_income_and_a_float_are_refused() -> None:
    with pytest.raises(BracketsError):
        natural_person_tax("-1", period_end=FY2024)
    with pytest.raises(MoneyError):
        natural_person_tax(1000.5, period_end=FY2024)


def test_the_sourced_brackets_are_not_marked_provisional() -> None:
    result = natural_person_tax("100000", period_end=FY2024)
    assert result["provisional"] is False
    assert result["provisional_label_ar"] == ""
    assert provisional_banner_ar(result) == ""


def test_the_corporate_rate_is_sourced_from_the_2015_gazette() -> None:
    """Law 96/2015 Article 49 first paragraph: 22.5% of net annual profit."""
    result = corporate_tax("1000000", period_end=FY2024)
    assert Decimal(result["tax"]) == Decimal("225000.00")
    assert result["source_id"] == "eg-income-tax-law-96-2015"
    assert "49" in result["citation"]
    assert result["provisional"] is False
    assert result["provisional_label_ar"] == ""
    assert provisional_banner_ar(result) == ""


def test_a_sourced_rate_can_be_used_as_a_final_figure() -> None:
    assert corporate_tax("1000000", period_end=FY2024, require_final=True)["tax"] == "225000.00"
    assert natural_person_tax("100000", period_end=FY2024, require_final=True)["tax"] == "9750.00"


def test_a_provisional_figure_still_cannot_be_used_as_a_final_one() -> None:
    """The mark stays wired even though no shipped number carries it today."""
    with pytest.raises(BracketsError, match="provisional"):
        refuse_if_final(True, True, "the corporate rate")
    refuse_if_final(True, False, "the corporate rate")
    banner = provisional_banner_ar(
        {"provisional": True, "provisional_reason_ar": "لا يوجد نص رسمي"}
    )
    assert PROVISIONAL_LABEL_AR in banner
    assert provisional_banner_ar({"provisional": False}) == ""


def test_no_shipped_rate_is_marked_provisional() -> None:
    pack = load_brackets_pack()
    assert not any(rate.get("provisional") for rate in pack.to_dict()["rates"])
    assert pack.to_dict()["unsourced_items"], "the remaining open items must stay declared"
    assert not any("الاعتبارية" in str(item.get("item_ar", "")) for item in pack.unsourced_items)


def test_the_table_comes_from_the_pack_the_caller_passed(tmp_path: Path) -> None:
    """F-06: a corrected pack answers with its own table, not the shipped one.

    Both bracket functions read the pack file through the loaded pack now. Before
    that they re-read the default path, so a caller who passed a corrected pack
    got the corrected version string over the shipped numbers.
    """
    shipped = Path(__file__).resolve().parents[1] / "src/omni/fiscal/data/eg-income-91-2005.json"
    raw = json.loads(shipped.read_text(encoding="utf-8"))
    raw["version"] = "2026.1.2"
    for entry in raw["rates"]:
        if entry["kind"] == "corporate":
            entry["rate"] = "0.20"
            entry["citation"] = "نسخة مصحّحة في الاختبار"
    edited = tmp_path / "eg-income-91-2005.json"
    edited.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
    pack = load_brackets_pack(edited)
    result = corporate_tax("1000000", period_end=date(2026, 6, 30), pack=pack)
    assert result["rate"] == "0.20"
    assert result["tax"] == "200000.00"
    assert result["pack"] == "eg-income-91@2026.1.2"
    assert result["citation"] == "نسخة مصحّحة في الاختبار"


def test_article13_exemption_is_off_by_default_and_says_so_in_arabic() -> None:
    """Parent decision: never silently skip the exemption, never apply it unasked."""
    result = natural_person_tax("600000", period_end=FY2024)
    assert result["article13_applied"] is False
    assert result["article13_exemption_egp"] == "20000"
    assert result["article13_exempted"] == "0"
    note = result["article13_note_ar"]
    assert "مش مطبّق" in note
    assert "تأكيد" in note
    assert "20000" in note
    assert Decimal(result["tax"]) == Decimal("124750.00")


def test_article13_exemption_applies_when_the_accountant_switches_it_on() -> None:
    result = natural_person_tax("600000", period_end=FY2024, apply_article13_exemption=True)
    assert result["article13_applied"] is True
    assert result["article13_exempted"] == "20000"
    assert Decimal(result["base"]) == Decimal("580000")
    assert Decimal(result["tax"]) == Decimal("119750.00")
    assert "طُبّق" in result["article13_note_ar"]


def test_article13_exemption_cannot_exceed_the_income() -> None:
    result = natural_person_tax("10000", period_end=FY2024, apply_article13_exemption=True)
    assert result["article13_exempted"] == "10000"
    assert Decimal(result["base"]) == 0
    assert Decimal(result["tax"]) == 0


def test_article13_exemption_cites_the_stored_source() -> None:
    result = natural_person_tax("600000", period_end=FY2024)
    assert result["article13_source_id"] == "eg-income-tax-law-7-2024"
    assert "13" in result["article13_citation"]
