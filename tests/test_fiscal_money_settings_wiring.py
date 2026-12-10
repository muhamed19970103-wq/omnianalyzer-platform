"""Every figure a project sees must round under the project's own money settings.

Batch 35, decision 5: the ratios, the tax recompute and the VAT three-way
reconciliation took the rounding law and places from nowhere in particular, so a
project that declares another law got half up anyway. Each test below fails on
the batch-34 tree, where none of these functions accepted ``settings``.
"""

from __future__ import annotations

from decimal import Decimal

from omni.fiscal.ratios import compute_ratios, horizontal_analysis, vertical_analysis
from omni.fiscal.recompute import recompute_tax
from omni.fiscal.settings import MoneySettings
from omni.fiscal.vat import LEDGER, VatDoc, reconcile_three_way
from omni.fiscal.withholding import WithholdingRule
from omni.fiscal.withholding import compute as compute_withholding

BANK = MoneySettings(law="half_even", places=2)
WHOLE = MoneySettings(law="half_up", places=0)


def test_vertical_analysis_rounds_under_the_project_law() -> None:
    figures = {"revenue": "1000", "cost_of_sales": "1.25"}
    default = vertical_analysis(figures)
    bank = vertical_analysis(figures, settings=BANK)
    assert default["shares_percent"]["cost_of_sales"] == "0.13"
    assert bank["shares_percent"]["cost_of_sales"] == "0.12"


def test_horizontal_analysis_rounds_under_the_project_law() -> None:
    current = {"revenue": "801"}
    prior = {"revenue": "800"}
    assert horizontal_analysis(current, prior)["rows"]["revenue"]["change_percent"] == "0.13"
    bank = horizontal_analysis(current, prior, settings=BANK)
    assert bank["rows"]["revenue"]["change_percent"] == "0.12"


def test_compute_ratios_rounds_under_the_project_law() -> None:
    figures = {"current_assets": "1", "current_liabilities": "8"}
    assert compute_ratios(figures)["current_ratio"].value == Decimal("0.1250")
    bank = compute_ratios(figures, places=3, settings=BANK)
    assert bank["current_ratio"].value == Decimal("0.125")


def test_recompute_tax_takes_its_law_and_places_from_the_project() -> None:
    default = recompute_tax("1", "0.125", "0.13")
    assert default.law == "half_up"
    assert default.rounded == Decimal("0.13")
    assert default.rounding_part == Decimal("0.005")
    bank = recompute_tax("1", "0.125", "0.13", settings=BANK)
    assert bank.law == "half_even"
    assert bank.places == 2
    assert bank.rounded == Decimal("0.12")
    assert bank.rounding_part == Decimal("-0.005")
    assert bank.real_part == Decimal("0.01")


def test_recompute_tax_still_honours_an_explicit_law_over_the_settings() -> None:
    result = recompute_tax("1", "0.125", "0.13", law="half_up", settings=BANK)
    assert result.law == "half_up"
    assert result.rounded == Decimal("0.13")


def test_vat_reconciliation_compares_at_the_project_places() -> None:
    ledger = [VatDoc(period="2026-01", net=Decimal("1000"), vat=Decimal("100.4"))]
    filed = [VatDoc(period="2026-01", net=Decimal("1000"), vat=Decimal("100.0"))]
    invoices = list(filed)
    default = reconcile_three_way(ledger, filed, invoices)
    assert default.is_reconciled is False
    assert default.rounding == {"law": "half_up", "places": 2}
    whole = reconcile_three_way(ledger, filed, invoices, settings=WHOLE)
    assert whole.is_reconciled is True
    assert whole.rounding == {"law": "half_up", "places": 0}
    assert whole.periods[0].totals[LEDGER] == Decimal("100")


def test_withholding_rounds_under_the_project_law() -> None:
    rule = WithholdingRule(
        payment_type="services", rate=Decimal("0.125"), source_id="s", citation="c"
    )
    assert compute_withholding("1", rule) == Decimal("0.13")
    assert compute_withholding("1", rule, settings=BANK) == Decimal("0.12")
    assert compute_withholding("1", rule, law="down") == Decimal("0.12")
