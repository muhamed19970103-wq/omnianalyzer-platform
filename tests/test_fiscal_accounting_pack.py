"""The accounting pack: article 23 to 27 figures read from the stored law, refusals by name."""

from __future__ import annotations

import inspect
from decimal import Decimal
from pathlib import Path

import pytest

from omni.fiscal import integrity
from omni.fiscal.depreciation import (
    AccountingPackError,
    accounting_pack,
    classify_accrual,
    depreciate,
    depreciate_group,
    machinery_deduction,
    next_base,
)
from omni.fiscal.framework import FrameworkError, compare, tag

ROOT = Path(__file__).resolve().parents[1]


def test_the_pack_loads_and_its_source_is_stored_and_matches() -> None:
    check = {c.pack_id: c for c in integrity.check(ROOT)}["accounting-eg"]
    assert check.loaded
    assert check.clean
    assert check.stored == check.sources == 4
    assert integrity.ledger_problems(ROOT) == []


def test_every_figure_is_verified_and_cites_the_stored_source() -> None:
    pack = accounting_pack()
    for entry in [*pack.raw["rates"], *pack.raw["thresholds"], *pack.raw["non_depreciable"]]:
        assert entry["verified"] is True, entry["kind"]
        assert entry["source_id"] in pack.sources
        assert entry["citation"]


@pytest.mark.parametrize(
    ("kind", "amount", "expected"),
    [
        ("depreciation_buildings_ships_aircraft", "1000000", "50000.00"),
        ("depreciation_intangibles_including_goodwill", "200000", "20000.00"),
        ("depreciation_computers_it_software_storage", "100000", "50000.00"),
        ("depreciation_other_assets", "100000", "25000.00"),
    ],
)
def test_article_25_rates(kind: str, amount: str, expected: str) -> None:
    assert depreciate(kind, amount).amount == Decimal(expected)


def test_a_base_at_or_under_the_article_26_limit_is_deducted_in_full() -> None:
    result = depreciate("depreciation_other_assets", "10000")
    assert result.amount == Decimal("10000.00")
    assert result.fully_deducted is True
    assert depreciate("depreciation_other_assets", "10000.01").fully_deducted is False


@pytest.mark.parametrize("kind", ["land", "artworks", "monuments", "jewelry"])
def test_a_non_depreciable_asset_is_refused_by_name(kind: str) -> None:
    with pytest.raises(AccountingPackError, match="not depreciable"):
        depreciate(kind, "1000")


def test_an_unknown_kind_and_a_deduction_kind_are_refused() -> None:
    with pytest.raises(AccountingPackError, match="not a rates kind"):
        depreciate("vehicles", "1000")
    with pytest.raises(AccountingPackError, match="own rule"):
        depreciate("production_machinery_deduction", "1000")


def test_article_27_deducts_thirty_percent_only_when_it_was_requested() -> None:
    """Law 17 of 2015: no request, no deduction, and articles 25/26 charge the cost."""
    assert machinery_deduction("1000000") == (Decimal("0.00"), Decimal("1000000"))
    deduction, base = machinery_deduction("1000000", requested=True)
    assert (deduction, base) == (Decimal("300000.00"), Decimal("700000.00"))


def test_article_26_base_and_negative_base_goes_to_profit() -> None:
    assert next_base("100000", additions="50000", depreciation="25000", proceeds="10000") == (
        Decimal("115000"),
        Decimal(0),
    )
    assert next_base("10000", proceeds="15000") == (Decimal(0), Decimal("5000"))


def test_a_provision_is_refused_as_a_deduction_and_an_accrual_goes_to_the_reviewer() -> None:
    provision = classify_accrual(True)
    assert provision["deductible"] is False
    assert provision["decision"] == "refused"
    assert "المادة 24" in provision["citation"]
    accrual = classify_accrual(False)
    assert accrual["deductible"] is None
    assert accrual["decision"] == "needs_reviewer"


def test_no_rate_is_written_in_the_engine_code() -> None:
    source = (ROOT / "src/omni/fiscal/depreciation.py").read_text(encoding="utf-8")
    for literal in ("0.05", "0.10", "0.25", "0.30", "0.50", "10000"):
        assert literal not in source, literal


def test_figures_from_two_frameworks_are_not_compared() -> None:
    ifrs, gaap = tag("revenue", "100", "IFRS"), tag("revenue", "90", "US_GAAP")
    with pytest.raises(FrameworkError, match="no documented mapping"):
        compare(ifrs, gaap)
    assert compare(ifrs, tag("revenue", "40", "IFRS")) == Decimal(60)
    assert ifrs.status_ar == "لم يُختبر"


def test_an_unstated_or_unknown_framework_is_refused() -> None:
    with pytest.raises(FrameworkError):
        tag("x", "1", "IAS")
    with pytest.raises(FrameworkError):
        compare(tag("x", "1", "UNSPECIFIED"), tag("x", "1", "UNSPECIFIED"))


def test_the_part_period_rule_is_stored_with_its_source() -> None:
    """ACC-01: the pack stores the rule, its source and its open caveat."""
    pack = accounting_pack()
    rule = pack.raw["part_period"][0]
    assert rule["kind"] == "none"
    assert rule["source_id"] in pack.sources
    assert "دون النظر إلى مدة استخدام" in rule["citation"]
    assert any("2026.2.0" in q for q in pack.raw["open_questions_ar"])
    open_defects = (ROOT / "docs/OPEN-DEFECTS.md").read_text(encoding="utf-8")
    assert "ACC-01" in open_defects
    assert not {"months", "days", "fraction"} & set(inspect.signature(depreciate).parameters)
    assert not {"months", "days", "fraction"} & set(inspect.signature(depreciate_group).parameters)
