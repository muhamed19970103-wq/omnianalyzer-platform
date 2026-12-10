"""Income tax figures from Law 151/2026: known answers, window limits, honest refusals."""

from __future__ import annotations

import json
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from omni.fiscal.incometax import (
    IncomeTaxError,
    bad_debt_check,
    dividend_tax,
    load_income_pack,
    presumptive_tax,
    real_estate_tax,
)
from omni.fiscal.money import MoneyError
from omni.fiscal.packs import PackError
from omni.fiscal.settings import MoneySettings

DAY = date(2026, 8, 1)
P0, P1 = date(2023, 1, 1), date(2023, 12, 31)


def test_pack_loads_with_source_and_review_flag() -> None:
    pack = load_income_pack()
    assert pack.review_required
    assert "eg-income-tax-law-151-2026" in pack.sources
    assert pack.unsourced_items, "the open items must stay declared"


def test_dividend_standard_is_ten_percent() -> None:
    result = dividend_tax("1000", day=DAY)
    assert Decimal(result["tax"]) == Decimal("100.00")
    assert result["rate"] == "0.10"


def test_dividend_on_listed_shares_is_five_percent() -> None:
    assert Decimal(dividend_tax("1000", day=DAY, listed=True)["tax"]) == Decimal("50.00")


def test_bonus_shares_carry_no_dividend_tax() -> None:
    assert Decimal(dividend_tax("1000", day=DAY, bonus_shares=True)["tax"]) == 0


def test_day_before_the_law_is_refused_not_guessed() -> None:
    with pytest.raises(PackError):
        dividend_tax("1000", day=date(2026, 7, 28))


def test_the_effective_day_is_covered() -> None:
    assert dividend_tax("100", day=date(2026, 7, 29))["tax"] == "10.00"


def test_dividend_rounding_follows_the_project_setting() -> None:
    assert dividend_tax("0.25", day=DAY, settings=MoneySettings(law="half_up"))["tax"] == "0.03"
    assert dividend_tax("0.25", day=DAY, settings=MoneySettings(law="half_even"))["tax"] == "0.02"


def test_a_float_amount_is_refused() -> None:
    with pytest.raises(MoneyError):
        dividend_tax(1000.5, day=DAY)


def test_negative_amount_is_refused() -> None:
    with pytest.raises(IncomeTaxError):
        dividend_tax("-1", day=DAY)


def test_real_estate_is_two_and_a_half_percent_of_gross() -> None:
    result = real_estate_tax("2000000", day=DAY)
    assert Decimal(result["tax"]) == Decimal("50000.00")
    assert result["payment_days"] == 60


@pytest.mark.parametrize(
    ("turnover", "tax"),
    [
        ("1500000", "7500.00"),
        ("2500000", "18750.00"),
        ("5000000", "50000.00"),
        ("10000000", "100000.00"),
    ],
)
def test_presumptive_turnover_bands(turnover: str, tax: str) -> None:
    assert presumptive_tax(turnover, period_start=P0, period_end=P1)["tax"] == tax


@pytest.mark.parametrize(
    ("turnover", "tax"),
    [
        ("100000", "1000"),
        ("250000", "2500"),
        ("499999", "2500"),
        ("500000", "5000"),
        ("999999", "5000"),
    ],
)
def test_presumptive_fixed_bands(turnover: str, tax: str) -> None:
    assert presumptive_tax(turnover, period_start=P0, period_end=P1)["tax"] == tax


def test_presumptive_tax_at_exactly_one_million_uses_band_p1() -> None:
    result = presumptive_tax("1000000", period_start=P0, period_end=P1)
    assert result["band"] == "p1"
    assert result["rate"] == "0.005"
    assert Decimal(result["tax"]) == Decimal("5000.00")
    assert "ثانيًا" in result["boundary_note_ar"]
    assert "٥٠٠٠" in result["boundary_note_ar"]


def test_the_boundary_note_only_appears_at_exactly_one_million() -> None:
    assert presumptive_tax("999999", period_start=P0, period_end=P1)["boundary_note_ar"] is None
    assert presumptive_tax("1000001", period_start=P0, period_end=P1)["boundary_note_ar"] is None


def test_above_ten_million_is_outside_the_article() -> None:
    with pytest.raises(IncomeTaxError):
        presumptive_tax("10000001", period_start=P0, period_end=P1)


@pytest.mark.parametrize(
    ("start", "end"),
    [(date(2021, 12, 31), date(2022, 6, 30)), (date(2025, 1, 1), date(2025, 12, 31))],
)
def test_a_period_outside_the_window_is_refused(start: date, end: date) -> None:
    with pytest.raises(IncomeTaxError):
        presumptive_tax("1500000", period_start=start, period_end=end)


def test_presumptive_never_goes_below_the_declared_tax() -> None:
    result = presumptive_tax("1500000", period_start=P0, period_end=P1, declared_tax="9000")
    assert result["tax"] == "9000"
    assert result["floor_note_ar"]


def test_bad_debts_within_limits_are_exempt_from_proceedings() -> None:
    result = bad_debt_check(["4000", "5000", "20000"], debtors_balance="1000000")
    assert result["exempt_from_proceedings"] == ["4000", "5000"]
    assert result["needs_proceedings"] == ["20000"]


def test_bad_debts_over_the_one_percent_cap_exempt_nothing() -> None:
    result = bad_debt_check(["6000", "6000"], debtors_balance="1000000")
    assert result["total_within_cap"] is False
    assert result["exempt_from_proceedings"] == []
    assert sorted(result["needs_proceedings"]) == ["6000", "6000"]


def test_every_result_names_its_source_and_review() -> None:
    for result in (dividend_tax("1", day=DAY), real_estate_tax("1", day=DAY)):
        assert result["source_id"] == "eg-income-tax-law-151-2026"
        assert "مراجعة" in result["review_note_ar"]


def test_the_presumptive_window_starts_in_2023_after_the_corrigendum() -> None:
    """Article 4 printed "January 2022"; the Official Gazette corrigendum corrects it to 2023."""
    pack_file = Path(__file__).resolve().parents[1] / "src/omni/fiscal/data/eg-income-2026.json"
    raw = json.loads(pack_file.read_text(encoding="utf-8"))
    assert raw["version"] == "2026.1.6"
    assert raw["presumptive"]["period_start_min"] == "2023-01-01"
    rule = next(r for r in raw["rules"] if r["rule_id"] == "eg-income-presumptive")
    assert "2023-01-01" in rule["statement_ar"]
    assert "الاستدراك" in rule["citation"]
    assert "eg-income-151-2026-corrigendum" in {source["id"] for source in raw["sources"]}


def test_a_period_that_starts_in_2022_is_outside_the_window() -> None:
    with pytest.raises(IncomeTaxError):
        presumptive_tax("1500000", period_start=date(2022, 1, 1), period_end=date(2022, 12, 31))
    result = presumptive_tax(
        "1500000", period_start=date(2023, 1, 1), period_end=date(2023, 12, 31)
    )
    assert result["tax"] == "7500.00"


PACK_FILE = Path(__file__).resolve().parents[1] / "src/omni/fiscal/data/eg-income-2026.json"


def test_the_payment_period_is_the_packs_number() -> None:
    """F-05: Article 43's sixty days is a dated pack constant, not a literal.

    The result names the threshold it used and the article it came from, so a
    reader can check the number without reading the code.
    """
    result = real_estate_tax("1000000", day=DAY)
    assert result["payment_days"] == 60
    assert result["payment_days_source_id"] == "eg-income-tax-law-151-2026"
    assert result["payment_days_citation"].startswith("المادة 43")
    raw = json.loads(PACK_FILE.read_text(encoding="utf-8"))
    entry = next(t for t in raw["thresholds"] if t["kind"] == "real_estate_payment_days")
    assert entry["value"] == "60"


def test_a_pack_with_another_payment_period_answers_with_it(tmp_path: Path) -> None:
    """F-05: the number comes from the pack, so a new pack changes the answer."""
    raw = json.loads(PACK_FILE.read_text(encoding="utf-8"))
    raw["version"] = "2026.1.5"
    for entry in raw["thresholds"]:
        if entry["kind"] == "real_estate_payment_days":
            entry["value"] = "90"
    edited = tmp_path / "eg-income-2026.json"
    edited.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
    result = real_estate_tax("1000000", day=DAY, pack=load_income_pack(edited))
    assert result["payment_days"] == 90


def test_the_presumptive_boundary_is_the_packs_number(tmp_path: Path) -> None:
    """F-05: the boundary note follows the pack's boundary, not a literal.

    The pack below moves the boundary to two million, and the note moves with it:
    on the shipped literal the note would still be looking at one million.
    """
    raw = json.loads(PACK_FILE.read_text(encoding="utf-8"))
    raw["version"] = "2026.1.5"
    raw["presumptive"]["boundary_turnover_egp"] = "2000000"
    edited = tmp_path / "eg-income-2026.json"
    edited.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
    pack = load_income_pack(edited)
    at = presumptive_tax("2000000", period_start=P0, period_end=P1, pack=pack)
    above = presumptive_tax("2000001", period_start=P0, period_end=P1, pack=pack)
    assert at["boundary_note_ar"]
    assert above["boundary_note_ar"] is None


def test_the_presumptive_ceiling_is_the_packs_number() -> None:
    """F-05: the top band's own ceiling is what refuses a larger turnover."""
    raw = json.loads(PACK_FILE.read_text(encoding="utf-8"))
    ceiling = max(
        Decimal(str(band["max_inclusive"]))
        if "max_inclusive" in band
        else Decimal(str(band["max_exclusive"]))
        for band in raw["presumptive"]["turnover_bands"]
    )
    with pytest.raises(IncomeTaxError, match=str(ceiling)):
        presumptive_tax(str(ceiling + 1), period_start=P0, period_end=P1)
