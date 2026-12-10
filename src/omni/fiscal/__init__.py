"""Accounting and tax pack: ledgers, reconciliation and jurisdiction rules.

Money is Decimal only. Every rule that decides an amount comes from a dated,
sourced pack, and every pack carries the note that a professional must review
it before it is relied on.
"""

from __future__ import annotations

from omni.fiscal.bank import (
    BookLine,
    Reconciliation,
    StatementLine,
    parse_statement_rows,
    reconcile,
)
from omni.fiscal.classify import ClassificationRule, ClassifiedLine, classify
from omni.fiscal.classify import load_rules as load_classification_rules
from omni.fiscal.consolidation import ConsolidationError, Entity, consolidate
from omni.fiscal.einvoice import InvoiceReport, validate_invoice
from omni.fiscal.fx import FxError, Rate, RateTable, convert
from omni.fiscal.ledger import (
    AccountBalance,
    GlLine,
    GlSummary,
    TrialBalance,
    analyse_gl,
    build_trial_balance,
)
from omni.fiscal.mapping import MappingResult, map_accounts, normalise
from omni.fiscal.money import (
    LAWS,
    MoneyError,
    RoundingLaw,
    as_decimal,
    money,
    round_by_law,
    sum_money,
)
from omni.fiscal.packs import PackError, load_pack, rate_on
from omni.fiscal.ratios import (
    Ratio,
    RatioError,
    compute_ratios,
    horizontal_analysis,
    vertical_analysis,
)
from omni.fiscal.recompute import Recompute, recompute_tax
from omni.fiscal.risk import RiskReport, RiskRule, score
from omni.fiscal.specific import (
    SpecificError,
    SpecificRate,
    load_repealed_rows,
    load_specific_rates,
    vat_on,
)
from omni.fiscal.specific import (
    charge as charge_specific,
)
from omni.fiscal.variance import VarianceError, standard_cost_variance, variance_report
from omni.fiscal.vat import Mismatch, ThreeWayVat, VatDoc, reconcile_three_way
from omni.fiscal.withholding import WithholdingRule
from omni.fiscal.withholding import check as check_withholding
from omni.fiscal.withholding import compute as compute_withholding
from omni.fiscal.withholding import load_rules as load_withholding_rules

__all__ = [
    "LAWS",
    "AccountBalance",
    "BookLine",
    "ClassificationRule",
    "ClassifiedLine",
    "ConsolidationError",
    "Entity",
    "FxError",
    "GlLine",
    "GlSummary",
    "InvoiceReport",
    "MappingResult",
    "Mismatch",
    "MoneyError",
    "PackError",
    "Rate",
    "RateTable",
    "Ratio",
    "RatioError",
    "Recompute",
    "Reconciliation",
    "RiskReport",
    "RiskRule",
    "RoundingLaw",
    "SpecificError",
    "SpecificRate",
    "StatementLine",
    "ThreeWayVat",
    "TrialBalance",
    "VarianceError",
    "VatDoc",
    "WithholdingRule",
    "analyse_gl",
    "as_decimal",
    "build_trial_balance",
    "charge_specific",
    "check_withholding",
    "classify",
    "compute_ratios",
    "compute_withholding",
    "consolidate",
    "convert",
    "horizontal_analysis",
    "load_classification_rules",
    "load_pack",
    "load_repealed_rows",
    "load_specific_rates",
    "load_withholding_rules",
    "map_accounts",
    "money",
    "normalise",
    "parse_statement_rows",
    "rate_on",
    "recompute_tax",
    "reconcile",
    "reconcile_three_way",
    "round_by_law",
    "score",
    "standard_cost_variance",
    "sum_money",
    "validate_invoice",
    "variance_report",
    "vat_on",
    "vertical_analysis",
]
