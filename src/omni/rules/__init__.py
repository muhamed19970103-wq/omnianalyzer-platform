"""Declarative, versioned, sourced rule packs, and the engine that runs them."""

from __future__ import annotations

from omni.rules.checksums import Check, iban_check, luhn_check, validate
from omni.rules.conflicts import Conflict, conflict_report, find_conflicts
from omni.rules.contracts import (
    ColumnContract,
    ContractReport,
    TableContract,
    check_contract,
    contract_from_schema,
)
from omni.rules.engine import PackEvaluation, RuleOutcome, evaluate_pack, evaluate_packs
from omni.rules.evaluator import EvaluationContext, EvaluationError, FxRate, FxTable, evaluate
from omni.rules.loader import RulePackError, load_rule_pack, validate_rule_pack
from omni.rules.models import (
    EffectiveWindow,
    Expression,
    FieldSpec,
    Jurisdiction,
    Rule,
    RulePack,
    RuleSeverity,
    RuleSource,
    RuleTestCase,
)
from omni.rules.normalize import (
    DateReading,
    NormalizedAddress,
    NormalizedName,
    fold,
    normalize_address,
    normalize_currency,
    normalize_digits,
    normalize_name,
    parse_date_text,
)
from omni.rules.quality import QualityCheck, QualityReport, evaluate_checks, standard_checks
from omni.rules.signing import Signature, Verification, sign_pack, verify_pack
from omni.rules.testing import measure_detection, run_pack_tests, seed_errors

__all__ = [
    "Check",
    "ColumnContract",
    "Conflict",
    "ContractReport",
    "DateReading",
    "EffectiveWindow",
    "EvaluationContext",
    "EvaluationError",
    "Expression",
    "FieldSpec",
    "FxRate",
    "FxTable",
    "Jurisdiction",
    "NormalizedAddress",
    "NormalizedName",
    "PackEvaluation",
    "QualityCheck",
    "QualityReport",
    "Rule",
    "RuleOutcome",
    "RulePack",
    "RulePackError",
    "RuleSeverity",
    "RuleSource",
    "RuleTestCase",
    "Signature",
    "TableContract",
    "Verification",
    "check_contract",
    "conflict_report",
    "contract_from_schema",
    "evaluate",
    "evaluate_checks",
    "evaluate_pack",
    "evaluate_packs",
    "find_conflicts",
    "fold",
    "iban_check",
    "load_rule_pack",
    "luhn_check",
    "measure_detection",
    "normalize_address",
    "normalize_currency",
    "normalize_digits",
    "normalize_name",
    "parse_date_text",
    "run_pack_tests",
    "seed_errors",
    "sign_pack",
    "standard_checks",
    "validate",
    "validate_rule_pack",
    "verify_pack",
]
