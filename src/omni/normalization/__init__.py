"""The normalization layer: read a written value, keep the trail, explain it in Arabic.

Every function here returns a record, never a bare value. The record holds the
value the pipeline produced, the trace of the rules that produced it, and the
Arabic sentence that explains it to the person whose data it is. A caller that
only wants the value reads ``.value`` or ``.key``; a report that has to prove
what happened reads ``.trace``; a user who asks why their name changed reads
``.explain_ar()``.
"""

from __future__ import annotations

from omni.normalization.conflicts import (
    RuleConflict,
    assert_no_conflicts,
    conflict_report,
    find_conflicts,
)
from omni.normalization.currencies import ISO_4217_CODES, is_iso_currency, minor_units, name_ar
from omni.normalization.dates import DateNormalization, hijri_display, read_date
from omni.normalization.money import MoneyPolicy, MoneyReading, read_money
from omni.normalization.names import (
    AddressNormalization,
    NameNormalization,
    read_address,
    read_name,
)
from omni.normalization.numbers import NumberReading, read_number, read_rate
from omni.normalization.pack import (
    NormalizationPack,
    PackError,
    build_pack,
    export_pack,
    load_verified_pack,
    verify_pack_file,
)
from omni.normalization.pipeline import FieldPolicy, NormalizedField, normalize_field
from omni.normalization.reasons import REASONS, Reason, message_ar, reason
from omni.normalization.reversal import ReversalReading, read_reversed_arabic
from omni.normalization.rules import (
    RETRIEVED_ON,
    NormalizationRule,
    UnknownRuleError,
    all_rules,
    catalogue_ar,
    catalogue_dict,
    explain,
    rule,
    rules_for,
)
from omni.normalization.text import (
    NormalizedText,
    has_arabic,
    has_diacritics,
    normalize_arabic_text,
    text_key,
)
from omni.normalization.trace import (
    GENESIS,
    NormalizationTrace,
    TraceBuilder,
    TraceStep,
    static_trace,
    verify_record,
)

__all__ = [
    "GENESIS",
    "ISO_4217_CODES",
    "REASONS",
    "RETRIEVED_ON",
    "AddressNormalization",
    "DateNormalization",
    "FieldPolicy",
    "MoneyPolicy",
    "MoneyReading",
    "NameNormalization",
    "NormalizationPack",
    "NormalizationRule",
    "NormalizationTrace",
    "NormalizedField",
    "NormalizedText",
    "NumberReading",
    "PackError",
    "Reason",
    "ReversalReading",
    "RuleConflict",
    "TraceBuilder",
    "TraceStep",
    "UnknownRuleError",
    "all_rules",
    "assert_no_conflicts",
    "build_pack",
    "catalogue_ar",
    "catalogue_dict",
    "conflict_report",
    "explain",
    "export_pack",
    "find_conflicts",
    "has_arabic",
    "has_diacritics",
    "hijri_display",
    "is_iso_currency",
    "load_verified_pack",
    "message_ar",
    "minor_units",
    "name_ar",
    "normalize_arabic_text",
    "normalize_field",
    "read_address",
    "read_date",
    "read_money",
    "read_name",
    "read_number",
    "read_rate",
    "read_reversed_arabic",
    "reason",
    "rule",
    "rules_for",
    "static_trace",
    "text_key",
    "verify_pack_file",
    "verify_record",
]
