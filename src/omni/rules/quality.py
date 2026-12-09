"""The data-quality rule library.

Two kinds of check, one report:

* expression checks, which are ordinary rules in the closed language and run in
  the same engine as regulatory rules;
* dataset checks, which need to see every row (uniqueness) or call a validator
  (a checksum), and therefore cannot be written as a per-record expression.

Every check carries a source. For data-quality checks the source is this
platform's own published policy, whose exact text is hashed into the citation,
so a check is as traceable as a tax rule.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from typing import Any, Literal

from omni.core.ids import sha256_text
from omni.rules.checksums import validate
from omni.rules.models import (
    EffectiveWindow,
    Expression,
    FieldSpec,
    Jurisdiction,
    Rule,
    RuleSeverity,
    RuleSource,
    RuleTestCase,
)

POLICY_TEXT = (
    "OmniAnalyzer data quality policy, version 1. A record is complete when every required "
    "field has a value; a key is unique when no two rows share it; a value is in range when it "
    "sits inside the published limits; an identifier is valid when its published checksum "
    "passes. A check that cannot run is reported as an error, never as a pass."
)

POLICY_SOURCE = RuleSource(
    source_id="DQ-POLICY-1",
    title="OmniAnalyzer data quality policy v1",
    publisher="OmniAnalyzer",
    document_sha256=sha256_text(POLICY_TEXT),
    retrieved_at=datetime(2026, 1, 1, tzinfo=UTC),
    citation="section 1 (completeness, uniqueness, ranges, identifiers)",
    language="en",
)

CheckKind = Literal[
    "not_null", "unique", "range", "in_set", "regex", "date_order", "sum_equals", "checksum"
]


@dataclass(frozen=True, slots=True)
class QualityCheck:
    """One data-quality check over a dataset."""

    check_id: str
    kind: CheckKind
    fields: tuple[str, ...]
    severity: RuleSeverity = RuleSeverity.MEDIUM
    params: Mapping[str, Any] = field(default_factory=dict)
    message_ar: str = ""
    message_en: str = ""
    source_ref: str = POLICY_SOURCE.source_id

    def to_dict(self) -> dict[str, Any]:
        """Serialise for the report."""
        return {
            "check_id": self.check_id,
            "kind": self.kind,
            "fields": list(self.fields),
            "severity": self.severity.value,
            "params": dict(self.params),
            "message_ar": self.message_ar,
            "message_en": self.message_en,
            "source_ref": self.source_ref,
        }


@dataclass(frozen=True, slots=True)
class CheckViolation:
    """One row that failed one check."""

    check_id: str
    row_index: int
    field_name: str
    detail: str
    severity: RuleSeverity = RuleSeverity.MEDIUM

    def to_dict(self) -> dict[str, Any]:
        """Serialise for the report."""
        return {
            "check_id": self.check_id,
            "row_index": self.row_index,
            "field": self.field_name,
            "detail": self.detail,
            "severity": self.severity.value,
        }


@dataclass(frozen=True, slots=True)
class QualityReport:
    """Every violation found in one pass over a dataset."""

    rows: int
    checks: int
    violations: tuple[CheckViolation, ...] = ()
    errors: tuple[str, ...] = ()

    def by_check(self) -> dict[str, int]:
        """Count violations per check id."""
        counts: dict[str, int] = {}
        for violation in self.violations:
            counts[violation.check_id] = counts.get(violation.check_id, 0) + 1
        return counts

    def to_dict(self) -> dict[str, Any]:
        """Serialise for the report."""
        return {
            "rows": self.rows,
            "checks": self.checks,
            "violations": len(self.violations),
            "by_check": self.by_check(),
            "errors": list(self.errors),
        }


def _as_decimal(value: Any) -> Decimal | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None


def evaluate_checks(
    checks: Sequence[QualityCheck], rows: Iterable[Mapping[str, Any]]
) -> QualityReport:
    """Run every dataset check over every row."""
    materialised = list(rows)
    violations: list[CheckViolation] = []
    errors: list[str] = []
    seen: dict[tuple[str, tuple[str, ...]], dict[Any, int]] = {}
    for check in checks:
        kind: str = check.kind
        if kind == "unique":
            for field_name in check.fields:
                seen[(check.check_id, (field_name,))] = {}
    for index, row in enumerate(materialised):
        for check in checks:
            kind = str(check.kind)
            if kind == "not_null":
                for field_name in check.fields:
                    if row.get(field_name) in (None, ""):
                        violations.append(
                            CheckViolation(
                                check.check_id,
                                index,
                                field_name,
                                "value is missing",
                                check.severity,
                            )
                        )
            elif kind == "unique":
                for field_name in check.fields:
                    key = row.get(field_name)
                    table = seen[(check.check_id, (field_name,))]
                    if key is None:
                        continue
                    if key in table:
                        violations.append(
                            CheckViolation(
                                check.check_id,
                                index,
                                field_name,
                                f"duplicate of row {table[key]}",
                                check.severity,
                            )
                        )
                    else:
                        table[key] = index
            elif kind == "range":
                field_name = check.fields[0]
                value = _as_decimal(row.get(field_name))
                low = _as_decimal(check.params.get("min"))
                high = _as_decimal(check.params.get("max"))
                if value is None:
                    continue
                if low is not None and value < low:
                    violations.append(
                        CheckViolation(
                            check.check_id,
                            index,
                            field_name,
                            f"{value} is below {low}",
                            check.severity,
                        )
                    )
                if high is not None and value > high:
                    violations.append(
                        CheckViolation(
                            check.check_id,
                            index,
                            field_name,
                            f"{value} is above {high}",
                            check.severity,
                        )
                    )
            elif kind == "in_set":
                field_name = check.fields[0]
                allowed = {str(item) for item in check.params.get("allowed", ())}
                value = row.get(field_name)
                if value is not None and str(value) not in allowed:
                    violations.append(
                        CheckViolation(
                            check.check_id,
                            index,
                            field_name,
                            f"{value!r} is not an allowed value",
                            check.severity,
                        )
                    )
            elif kind == "regex":
                field_name = check.fields[0]
                pattern = re.compile(str(check.params["pattern"]))
                value = row.get(field_name)
                if value is not None and not pattern.fullmatch(str(value)):
                    violations.append(
                        CheckViolation(
                            check.check_id,
                            index,
                            field_name,
                            "value does not match the pattern",
                            check.severity,
                        )
                    )
            elif kind == "date_order":
                first, second = check.fields
                start, end = row.get(first), row.get(second)
                if start and end and str(start) > str(end):
                    violations.append(
                        CheckViolation(
                            check.check_id,
                            index,
                            first,
                            f"{start} is after {end}",
                            check.severity,
                        )
                    )
            elif kind == "sum_equals":
                total_field = check.fields[0]
                parts = check.fields[1:]
                total = _as_decimal(row.get(total_field))
                if total is None:
                    continue
                subtotal = sum(
                    (_as_decimal(row.get(part)) or Decimal("0") for part in parts), Decimal("0")
                )
                if subtotal != total:
                    violations.append(
                        CheckViolation(
                            check.check_id,
                            index,
                            total_field,
                            f"{total_field}={total} but the parts sum to {subtotal}",
                            check.severity,
                        )
                    )
            elif kind == "checksum":
                field_name = check.fields[0]
                value = row.get(field_name)
                if value in (None, ""):
                    continue
                result = validate(str(check.params.get("validator", "")), str(value))
                if not result.ok:
                    violations.append(
                        CheckViolation(
                            check.check_id, index, field_name, result.reason, check.severity
                        )
                    )
            else:
                errors.append(f"unknown check kind {kind!r} in {check.check_id}")
    return QualityReport(
        rows=len(materialised),
        checks=len(checks),
        violations=tuple(violations),
        errors=tuple(errors),
    )


def _expression_for(check: QualityCheck) -> tuple[Expression, list[FieldSpec]]:
    field_name = check.fields[0]
    if check.kind == "not_null":
        return Expression(
            op="not", args=[Expression(op="is_null", args=[Expression(ref=field_name)])]
        ), [
            FieldSpec(
                name=field_name,
                dtype="text",
                required=False,
                description_ar="الحقل المطلوب",
                description_en="the required field",
            )
        ]
    if check.kind == "range":
        args = [Expression(ref=field_name)]
        if check.params.get("min") is not None:
            args.append(
                Expression(
                    op="ge",
                    args=[Expression(ref=field_name), Expression(const=str(check.params["min"]))],
                )
            )
            return Expression(op="and", args=args[1:]), [
                FieldSpec(
                    name=field_name,
                    dtype="money",
                    required=True,
                    description_ar="القيمة",
                    description_en="the value",
                )
            ]
        return Expression(
            op="le", args=[Expression(ref=field_name), Expression(const=str(check.params["max"]))]
        ), [
            FieldSpec(
                name=field_name,
                dtype="money",
                required=True,
                description_ar="القيمة",
                description_en="the value",
            )
        ]
    if check.kind == "in_set":
        options = [Expression(const=str(item)) for item in check.params.get("allowed", ())]
        return Expression(op="in", args=[Expression(ref=field_name), *options]), [
            FieldSpec(
                name=field_name,
                dtype="text",
                required=True,
                description_ar="القيمة",
                description_en="the value",
            )
        ]
    raise ValueError(f"check kind {check.kind!r} has no expression form")


def as_rule(
    check: QualityCheck,
    *,
    jurisdiction: Jurisdiction | None = None,
    window: EffectiveWindow | None = None,
    sample: Mapping[str, Any] | None = None,
) -> Rule:
    """Convert a check into a rule of the declarative engine.

    Only the check kinds that fit the closed expression language convert; the
    rest stay dataset checks, which is why :func:`evaluate_checks` exists.
    """
    expression, inputs = _expression_for(check)
    given = dict(sample or {})
    for spec in inputs:
        given.setdefault(spec.name, "x" if spec.dtype == "text" else "1")
    return Rule(
        rule_id=f"DQ-{check.check_id.upper().replace('_', '-')[:40]}",
        name_ar=check.message_ar or check.check_id,
        name_en=check.message_en or check.check_id,
        description_ar=check.message_ar or check.check_id,
        description_en=check.message_en or check.check_id,
        severity=check.severity,
        category="data-quality",
        jurisdiction=jurisdiction or Jurisdiction(country_code="EG"),
        window=window or EffectiveWindow(effective_from=datetime(2026, 1, 1, tzinfo=UTC).date()),
        source_refs=[POLICY_SOURCE.source_id],
        inputs=inputs,
        expression=expression,
        message_ar=check.message_ar or "فشل فحص جودة البيانات",
        message_en=check.message_en or "the data-quality check failed",
        tests=[
            RuleTestCase(
                case_id=f"{check.check_id}-case-1",
                given=given,
                expect_result=True,
            )
        ],
    )


def policy_source() -> RuleSource:
    """The citation every data-quality check carries."""
    return POLICY_SOURCE


def standard_checks() -> list[QualityCheck]:
    """The checks the platform applies to any invoice-like dataset."""
    return [
        QualityCheck(
            check_id="invoice_no_present",
            kind="not_null",
            fields=("invoice_no",),
            severity=RuleSeverity.HIGH,
            message_ar="رقم الفاتورة مطلوب",
            message_en="the invoice number is required",
        ),
        QualityCheck(
            check_id="invoice_no_unique",
            kind="unique",
            fields=("invoice_no",),
            severity=RuleSeverity.HIGH,
            message_ar="رقم الفاتورة مكرر",
            message_en="the invoice number is duplicated",
        ),
        QualityCheck(
            check_id="total_positive",
            kind="range",
            fields=("total",),
            params={"min": "0"},
            severity=RuleSeverity.HIGH,
            message_ar="الإجمالي يجب أن يكون موجبًا",
            message_en="the total must be positive",
        ),
        QualityCheck(
            check_id="total_equals_lines",
            kind="sum_equals",
            fields=("total", "subtotal", "tax"),
            severity=RuleSeverity.HIGH,
            message_ar="الإجمالي لا يساوي الفرعي زائد الضريبة",
            message_en="the total does not equal the subtotal plus the tax",
        ),
        QualityCheck(
            check_id="currency_known",
            kind="in_set",
            fields=("currency",),
            params={"allowed": ("EGP", "USD", "EUR", "SAR", "AED")},
            severity=RuleSeverity.MEDIUM,
            message_ar="العملة غير معروفة",
            message_en="the currency is not a known code",
        ),
        QualityCheck(
            check_id="issue_before_due",
            kind="date_order",
            fields=("issue_date", "due_date"),
            severity=RuleSeverity.MEDIUM,
            message_ar="تاريخ الإصدار بعد تاريخ الاستحقاق",
            message_en="the issue date is after the due date",
        ),
        QualityCheck(
            check_id="iban_valid",
            kind="checksum",
            fields=("iban",),
            params={"validator": "iban"},
            severity=RuleSeverity.HIGH,
            message_ar="رقم IBAN غير صحيح",
            message_en="the IBAN is not valid",
        ),
        QualityCheck(
            check_id="tax_id_valid",
            kind="checksum",
            fields=("tax_id",),
            params={"validator": "eg-tr"},
            severity=RuleSeverity.MEDIUM,
            message_ar="الرقم الضريبي غير صحيح الشكل",
            message_en="the tax id does not have the expected shape",
        ),
    ]
