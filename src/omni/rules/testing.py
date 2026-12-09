"""The rule testing framework, and seeded-error measurement.

A pack ships test cases; this module runs them and reports every failure with
the case id. It also seeds known errors into a clean dataset and measures how
many of them the rules caught, per error type, as a number rather than a claim.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any, Literal

from omni.rules.engine import evaluate_rule
from omni.rules.models import Rule, RulePack, RuleTestCase
from omni.rules.quality import CheckViolation, QualityCheck, evaluate_checks

ErrorKind = Literal[
    "missing_value",
    "duplicate_key",
    "out_of_range",
    "bad_checksum",
    "date_order",
    "unknown_code",
    "wrong_sum",
]


@dataclass(frozen=True, slots=True)
class CaseResult:
    """The result of one rule test case."""

    case_id: str
    rule_id: str
    expected: bool
    actual: bool | None
    passed: bool
    detail: str = ""

    def to_dict(self) -> dict[str, Any]:
        """Serialise for the report."""
        return {
            "case_id": self.case_id,
            "rule_id": self.rule_id,
            "expected": self.expected,
            "actual": self.actual,
            "passed": self.passed,
            "detail": self.detail,
        }


@dataclass(frozen=True, slots=True)
class PackTestReport:
    """Every case of a pack, and whether the pack behaves as it says."""

    pack_id: str
    version: str
    results: tuple[CaseResult, ...] = ()

    @property
    def passed(self) -> int:
        """Number of cases that behaved as declared."""
        return sum(1 for result in self.results if result.passed)

    @property
    def failed(self) -> int:
        """Number of cases that did not."""
        return len(self.results) - self.passed

    def failures(self) -> list[CaseResult]:
        """The failing cases only."""
        return [result for result in self.results if not result.passed]

    def to_dict(self) -> dict[str, Any]:
        """Serialise for the report."""
        return {
            "pack_id": self.pack_id,
            "version": self.version,
            "cases": len(self.results),
            "passed": self.passed,
            "failed": self.failed,
            "failures": [result.to_dict() for result in self.failures()],
        }


def run_rule_case(rule: Rule, case: RuleTestCase, *, on_date: Any) -> CaseResult:
    """Run one case against its rule."""
    outcome = evaluate_rule(rule, case.given, on_date=on_date, jurisdiction=rule.jurisdiction)
    if outcome.status in {"skipped", "error"}:
        return CaseResult(
            case_id=case.case_id,
            rule_id=rule.rule_id,
            expected=case.expect_result,
            actual=None,
            passed=False,
            detail=f"the rule did not run: {outcome.detail}",
        )
    actual = outcome.status == "passed"
    message_ok = True
    if not actual and case.expect_message_contains:
        message_ok = case.expect_message_contains in outcome.message_ar or (
            case.expect_message_contains in outcome.message_en
        )
    return CaseResult(
        case_id=case.case_id,
        rule_id=rule.rule_id,
        expected=case.expect_result,
        actual=actual,
        passed=actual == case.expect_result and message_ok,
        detail="" if message_ok else "the violation message did not contain the expected text",
    )


def run_rule_tests(rule: Rule, *, on_date: Any | None = None) -> list[CaseResult]:
    """Run every case of one rule, on a date inside its window."""
    day = on_date or rule.window.effective_from
    return [run_rule_case(rule, case, on_date=day) for case in rule.tests]


def run_pack_tests(pack: RulePack) -> PackTestReport:
    """Run every test case of a pack, each on a date inside its rule's window."""
    results: list[CaseResult] = []
    for rule in sorted(pack.rules, key=lambda rule: rule.rule_id):
        results.extend(run_rule_tests(rule))
    return PackTestReport(pack_id=pack.pack_id, version=pack.version, results=tuple(results))


@dataclass(frozen=True, slots=True)
class SeededError:
    """One error that was planted, and where."""

    error_id: str
    kind: ErrorKind
    row_index: int
    field_name: str
    original: Any
    corrupted: Any

    def to_dict(self) -> dict[str, Any]:
        """Serialise for the report."""
        return {
            "error_id": self.error_id,
            "kind": self.kind,
            "row_index": self.row_index,
            "field": self.field_name,
            "original": str(self.original),
            "corrupted": str(self.corrupted),
        }


def seed_errors(
    rows: Sequence[Mapping[str, Any]], plan: Sequence[tuple[ErrorKind, int, str]]
) -> tuple[list[dict[str, Any]], list[SeededError]]:
    """Plant the planned errors and return the corrupted rows with the truth list."""
    corrupted = [dict(row) for row in rows]
    planted: list[SeededError] = []
    for index, (kind, row_index, field_name) in enumerate(plan):
        row = corrupted[row_index]
        original = row.get(field_name)
        if kind == "missing_value":
            row[field_name] = None
        elif kind == "duplicate_key":
            row[field_name] = corrupted[0].get(field_name)
        elif kind == "out_of_range":
            row[field_name] = "-1"
        elif kind == "bad_checksum":
            value = str(row.get(field_name) or "")
            row[field_name] = value[:-1] + ("1" if value.endswith("2") else "2")
        elif kind == "date_order":
            first = row.get("issue_date")
            row["issue_date"] = row.get("due_date")
            row["due_date"] = first
        elif kind == "unknown_code":
            row[field_name] = "XYZ"
        elif kind == "wrong_sum":
            row["total"] = str((_decimal_safe(row.get("total")) or 0) + 5)
        planted.append(
            SeededError(
                error_id=f"seed-{index:03d}",
                kind=kind,
                row_index=row_index,
                field_name=field_name,
                original=original,
                corrupted=row.get(field_name),
            )
        )
    return corrupted, planted


def _decimal_safe(value: Any) -> Any:
    """Parse a value as a Decimal, or return None."""
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None


def detection_rate(
    planted: Iterable[SeededError], violations: Iterable[CheckViolation]
) -> dict[str, dict[str, Any]]:
    """Measure how many planted errors were caught, per error type."""
    found = {(violation.row_index, violation.field_name) for violation in violations}
    by_field = {(violation.row_index, violation.check_id) for violation in violations}
    summary: dict[str, dict[str, Any]] = {}
    for error in planted:
        bucket = summary.setdefault(error.kind, {"injected": 0, "detected": 0, "missed": []})
        bucket["injected"] += 1
        hit = (error.row_index, error.field_name) in found
        if error.kind == "date_order":
            hit = hit or any(row == error.row_index for row, _ in by_field)
        if hit:
            bucket["detected"] += 1
        else:
            bucket["missed"].append(error.error_id)
    for bucket in summary.values():
        injected = bucket["injected"]
        bucket["rate"] = round(bucket["detected"] / injected, 4) if injected else 0.0
    return summary


def measure_detection(
    checks: Sequence[QualityCheck],
    rows: Sequence[Mapping[str, Any]],
    plan: Sequence[tuple[ErrorKind, int, str]],
) -> dict[str, Any]:
    """Seed, run the checks, and report the detection rate per error type."""
    corrupted, planted = seed_errors(rows, plan)
    report = evaluate_checks(checks, corrupted)
    rates = detection_rate(planted, report.violations)
    total_injected = sum(bucket["injected"] for bucket in rates.values())
    total_detected = sum(bucket["detected"] for bucket in rates.values())
    return {
        "rows": len(corrupted),
        "injected": total_injected,
        "detected": total_detected,
        "overall_rate": round(total_detected / total_injected, 4) if total_injected else 0.0,
        "by_kind": rates,
        "violations": len(report.violations),
    }
