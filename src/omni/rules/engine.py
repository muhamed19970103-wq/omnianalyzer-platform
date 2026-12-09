"""The rules engine: which rules apply today, and what they say about a record.

The engine is deterministic. Rules run in ``rule_id`` order, a rule that is out
of force on the evaluation date is reported as ``skipped`` rather than silently
dropped, and a missing input is an ``error`` on that rule, never a pass.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Literal

from omni.rules.evaluator import EvaluationContext, EvaluationError, FxTable, evaluate
from omni.rules.models import Jurisdiction, Rule, RulePack, RuleSeverity

OutcomeStatus = Literal["passed", "violated", "skipped", "error"]


@dataclass(frozen=True, slots=True)
class RuleOutcome:
    """What one rule said about one record."""

    rule_id: str
    status: OutcomeStatus
    severity: RuleSeverity | None = None
    message_ar: str = ""
    message_en: str = ""
    category: str = ""
    detail: str = ""

    @property
    def is_violation(self) -> bool:
        """True only when the rule ran and the record failed it."""
        return self.status == "violated"

    def to_dict(self) -> dict[str, Any]:
        """Serialise for the report."""
        return {
            "rule_id": self.rule_id,
            "status": self.status,
            "severity": self.severity.value if self.severity else None,
            "message_ar": self.message_ar,
            "message_en": self.message_en,
            "category": self.category,
            "detail": self.detail,
        }


@dataclass(frozen=True, slots=True)
class PackEvaluation:
    """The result of running one pack against one record."""

    pack_id: str
    version: str
    content_hash: str
    on_date: date
    outcomes: tuple[RuleOutcome, ...] = ()

    @property
    def violations(self) -> tuple[RuleOutcome, ...]:
        """The outcomes that failed the record."""
        return tuple(outcome for outcome in self.outcomes if outcome.is_violation)

    @property
    def errors(self) -> tuple[RuleOutcome, ...]:
        """The outcomes where a rule could not be evaluated."""
        return tuple(outcome for outcome in self.outcomes if outcome.status == "error")

    @property
    def skipped(self) -> tuple[RuleOutcome, ...]:
        """The outcomes where a rule was out of force."""
        return tuple(outcome for outcome in self.outcomes if outcome.status == "skipped")

    def summary(self) -> dict[str, Any]:
        """Counts by status, for a report line."""
        return {
            "pack_id": self.pack_id,
            "version": self.version,
            "content_hash": self.content_hash,
            "on_date": self.on_date.isoformat(),
            "rules": len(self.outcomes),
            "violations": len(self.violations),
            "errors": len(self.errors),
            "skipped": len(self.skipped),
        }


def _today() -> date:
    """The local calendar date, which is the calendar the rules are stated in."""
    return date.today()  # noqa: DTZ011 - a rule window is a local calendar date, not an instant


def jurisdiction_matches(rule: Jurisdiction, target: Jurisdiction) -> bool:
    """True when the rule's jurisdiction covers the target's."""
    if rule.country_code != target.country_code:
        return False
    if rule.subdivision is not None and rule.subdivision != target.subdivision:
        return False
    return rule.tax_system is None or rule.tax_system == target.tax_system


def evaluate_rule(
    rule: Rule,
    record: Mapping[str, Any],
    *,
    on_date: date,
    jurisdiction: Jurisdiction,
    fx: FxTable | None = None,
) -> RuleOutcome:
    """Run one rule against one record."""
    if not rule.window.covers(on_date):
        return RuleOutcome(
            rule_id=rule.rule_id,
            status="skipped",
            severity=rule.severity,
            category=rule.category,
            detail=f"not in force on {on_date.isoformat()}",
        )
    if not jurisdiction_matches(rule.jurisdiction, jurisdiction):
        return RuleOutcome(
            rule_id=rule.rule_id,
            status="skipped",
            severity=rule.severity,
            category=rule.category,
            detail="jurisdiction does not match",
        )
    specs = {spec.name: spec for spec in rule.inputs}
    missing = [
        spec.name
        for spec in rule.inputs
        if spec.required and (spec.name not in record or record[spec.name] is None)
    ]
    if missing:
        return RuleOutcome(
            rule_id=rule.rule_id,
            status="error",
            severity=rule.severity,
            category=rule.category,
            detail=f"missing required inputs: {sorted(missing)}",
        )
    context = EvaluationContext(
        record=record, on_date=on_date, jurisdiction=jurisdiction, fx=fx, specs=specs
    )
    try:
        result = evaluate(rule.expression, context)
    except EvaluationError as error:
        return RuleOutcome(
            rule_id=rule.rule_id,
            status="error",
            severity=rule.severity,
            category=rule.category,
            detail=f"{error.code}: {error.message}",
        )
    passed = bool(result)
    return RuleOutcome(
        rule_id=rule.rule_id,
        status="passed" if passed else "violated",
        severity=rule.severity,
        message_ar="" if passed else rule.message_ar,
        message_en="" if passed else rule.message_en,
        category=rule.category,
    )


def evaluate_pack(
    pack: RulePack,
    record: Mapping[str, Any],
    *,
    on_date: date | None = None,
    jurisdiction: Jurisdiction | None = None,
    fx: FxTable | None = None,
) -> PackEvaluation:
    """Run every rule of one pack against one record."""
    day = on_date or _today()
    scope = jurisdiction or pack.jurisdiction
    outcomes = tuple(
        evaluate_rule(rule, record, on_date=day, jurisdiction=scope, fx=fx)
        for rule in sorted(pack.rules, key=lambda rule: rule.rule_id)
    )
    return PackEvaluation(
        pack_id=pack.pack_id,
        version=pack.version,
        content_hash=pack.content_hash,
        on_date=day,
        outcomes=outcomes,
    )


def evaluate_packs(
    packs: Iterable[RulePack],
    record: Mapping[str, Any],
    *,
    on_date: date | None = None,
    jurisdiction: Jurisdiction | None = None,
    fx: FxTable | None = None,
) -> list[PackEvaluation]:
    """Run every pack whose window covers the day, in pack id order."""
    day = on_date or _today()
    active = [pack for pack in packs if pack.window.covers(day)]
    return [
        evaluate_pack(pack, record, on_date=day, jurisdiction=jurisdiction, fx=fx)
        for pack in sorted(active, key=lambda pack: (pack.pack_id, pack.version))
    ]


@dataclass(frozen=True, slots=True)
class RecordReport:
    """Every violation and error across a set of packs, for one record."""

    evaluations: tuple[PackEvaluation, ...] = ()
    notes: tuple[str, ...] = field(default_factory=tuple)

    def violations(self) -> list[RuleOutcome]:
        """All violations across packs."""
        return [outcome for pack in self.evaluations for outcome in pack.violations]

    def errors(self) -> list[RuleOutcome]:
        """All evaluation errors across packs."""
        return [outcome for pack in self.evaluations for outcome in pack.errors]

    def to_dict(self) -> dict[str, Any]:
        """Serialise for the report."""
        return {
            "packs": [pack.summary() for pack in self.evaluations],
            "violations": [outcome.to_dict() for outcome in self.violations()],
            "errors": [outcome.to_dict() for outcome in self.errors()],
            "notes": list(self.notes),
        }
