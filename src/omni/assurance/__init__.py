"""Audit pack: the tests an auditor runs on a ledger, each one explaining itself.

Benford's law, sequence gaps and duplicates, round-number and threshold
clustering, journal-entry tests, sampling, three-way match, aging, vendor
duplication and segregation of duties. Every report carries the numbers it was
computed from, and every conclusion names the rule that produced it.
"""

from __future__ import annotations

from omni.assurance.aging import AgingReport, OpenItem, age
from omni.assurance.benford import (
    BenfordReport,
    benford_test,
    expected_distribution,
    leading_digits,
    second_digit_distribution,
    second_digit_test,
    second_digits,
)
from omni.assurance.depreciation import (
    Asset,
    DepreciationFinding,
    DepreciationReport,
    check_depreciation,
    expected_charge,
    schedule,
    straight_line_charge,
)
from omni.assurance.engine import (
    RULES,
    Finding,
    Reference,
    Severity,
    View,
    run_assurance,
    summarise,
)
from omni.assurance.journal import (
    Entry,
    JournalReport,
    reversals,
    run_journal_tests,
    split_entries,
)
from omni.assurance.roundness import (
    RoundnessReport,
    roundness,
    threshold_clustering,
)
from omni.assurance.sampling import (
    ProjectionReport,
    Sample,
    StratumProjection,
    StratumSample,
    attribute_upper_limit,
    mus_sample,
    mus_upper_limit,
    project_strata,
    random_sample,
    reliability_factor,
)
from omni.assurance.sequence import SequenceReport, analyse_sequence, parse_numbers
from omni.assurance.sod import SodReport, SodViolation, check_sod, map_role
from omni.assurance.threeway import (
    InvoiceLine,
    MatchReport,
    PoLine,
    ReceiptLine,
    match,
)
from omni.assurance.vendors import (
    RelatedPartyIndicator,
    Vendor,
    VendorMatch,
    duplicate_vendors,
    related_party_indicators,
)
from omni.assurance.workingpaper import (
    TICK_MARKS,
    Section,
    WorkingPaper,
    WorkingPaperError,
    next_index,
)

__all__ = [
    "RULES",
    "TICK_MARKS",
    "AgingReport",
    "Asset",
    "BenfordReport",
    "DepreciationFinding",
    "DepreciationReport",
    "Entry",
    "Finding",
    "InvoiceLine",
    "JournalReport",
    "MatchReport",
    "OpenItem",
    "PoLine",
    "ProjectionReport",
    "ReceiptLine",
    "Reference",
    "RelatedPartyIndicator",
    "RoundnessReport",
    "Sample",
    "Section",
    "SequenceReport",
    "Severity",
    "SodReport",
    "SodViolation",
    "StratumProjection",
    "StratumSample",
    "Vendor",
    "VendorMatch",
    "View",
    "WorkingPaper",
    "WorkingPaperError",
    "age",
    "analyse_sequence",
    "attribute_upper_limit",
    "benford_test",
    "check_depreciation",
    "check_sod",
    "duplicate_vendors",
    "expected_charge",
    "expected_distribution",
    "leading_digits",
    "map_role",
    "match",
    "mus_sample",
    "mus_upper_limit",
    "next_index",
    "parse_numbers",
    "project_strata",
    "random_sample",
    "related_party_indicators",
    "reliability_factor",
    "reversals",
    "roundness",
    "run_assurance",
    "run_journal_tests",
    "schedule",
    "second_digit_distribution",
    "second_digit_test",
    "second_digits",
    "split_entries",
    "straight_line_charge",
    "summarise",
    "threshold_clustering",
]
