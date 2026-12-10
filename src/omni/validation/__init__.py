"""The validation layer: findings a person can read, and a record of every decision.

The layer reads values the normalization layer produced and says whether they may
be used: the arithmetic of a document closes, an identifier passes its checksum,
a field is present and inside its declared range, a value is confident enough to
enter a total. It never repairs anything, and every finding carries a code, an
Arabic sentence, the evidence, and the rule or standard it comes from.
"""

from __future__ import annotations

from omni.validation.arithmetic import (
    DEFAULT_TOLERANCE,
    LineItem,
    MoneyPathError,
    as_decimal,
    check_cross_foot,
    check_line_totals,
    check_lines_sum,
    check_net_plus_tax,
    check_no_floats,
    check_tax,
    validate_invoice_math,
)
from omni.validation.checks import (
    CHECK_KINDS,
    FieldCheck,
    check_allowed,
    check_date_order,
    check_pattern,
    check_range,
    check_required,
    check_sum_equals,
    check_unique,
    validate_rows,
)
from omni.validation.checksums import (
    IDENTIFIER_KINDS,
    validate_column,
    validate_identifier,
)
from omni.validation.codes import CODES, FindingSpec, catalogue, spec
from omni.validation.confidence import DEFAULT_THRESHOLD, ConfidenceGate, Decision
from omni.validation.datasets import (
    ENTRY_PATHS,
    EntryPath,
    check_dataset,
    check_frame,
    check_relation,
    check_table,
    gate_all,
    gated,
    shape_of,
)
from omni.validation.findings import (
    Finding,
    ValidationReport,
    finding,
    lift,
    registered_codes,
    report,
)
from omni.validation.imports import (
    ADMIT,
    REJECT,
    REVIEW,
    ImportRejectedError,
    ImportVerdict,
    check_file,
    check_preview,
    inspect_table,
)
from omni.validation.ledger import GENESIS as LEDGER_GENESIS
from omni.validation.ledger import KINDS, DecisionLedger, LedgerEntry
from omni.validation.seeded import (
    DetectionReport,
    measure_all,
    measure_gate,
    measure_invoice,
)

__all__ = [
    "ADMIT",
    "CHECK_KINDS",
    "CODES",
    "DEFAULT_THRESHOLD",
    "DEFAULT_TOLERANCE",
    "ENTRY_PATHS",
    "IDENTIFIER_KINDS",
    "KINDS",
    "LEDGER_GENESIS",
    "REJECT",
    "REVIEW",
    "ConfidenceGate",
    "Decision",
    "DecisionLedger",
    "DetectionReport",
    "EntryPath",
    "FieldCheck",
    "Finding",
    "FindingSpec",
    "ImportRejected",
    "ImportRejectedError",
    "ImportVerdict",
    "LedgerEntry",
    "LineItem",
    "MoneyPathError",
    "ValidationReport",
    "as_decimal",
    "catalogue",
    "check_allowed",
    "check_cross_foot",
    "check_dataset",
    "check_date_order",
    "check_file",
    "check_frame",
    "check_line_totals",
    "check_lines_sum",
    "check_net_plus_tax",
    "check_no_floats",
    "check_pattern",
    "check_preview",
    "check_range",
    "check_relation",
    "check_required",
    "check_sum_equals",
    "check_table",
    "check_tax",
    "check_unique",
    "finding",
    "gate_all",
    "gated",
    "inspect_table",
    "lift",
    "measure_all",
    "measure_gate",
    "measure_invoice",
    "registered_codes",
    "report",
    "shape_of",
    "spec",
    "validate_column",
    "validate_identifier",
    "validate_invoice_math",
    "validate_rows",
]
