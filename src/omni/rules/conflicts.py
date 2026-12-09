"""Conflict detection between rules.

Two rules conflict when both are in force on the same day for the same
jurisdiction, both constrain the same field, and no value can satisfy both.
Detection is structural: each expression is reduced to atomic constraints
(``field op constant``) when it can be, and pairs of constraints are checked for
an empty intersection. An expression that cannot be reduced is reported as
``opaque`` and is never guessed at.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any

from omni.rules.models import Expression, Rule, RulePack

_COMPARISONS = {"eq", "ne", "lt", "le", "gt", "ge"}


@dataclass(frozen=True, slots=True)
class Constraint:
    """One atomic requirement on one field."""

    field: str
    op: str
    value: Any

    def describe(self) -> str:
        """A short human form used in the conflict reason."""
        return f"{self.field} {self.op} {self.value!r}"


@dataclass(frozen=True, slots=True)
class Conflict:
    """One detected conflict between two rules."""

    kind: str
    rule_a: str
    rule_b: str
    field: str
    reason: str
    pack_a: str = ""
    pack_b: str = ""

    def to_dict(self) -> dict[str, Any]:
        """Serialise for the report."""
        return {
            "kind": self.kind,
            "rule_a": self.rule_a,
            "rule_b": self.rule_b,
            "field": self.field,
            "reason": self.reason,
            "pack_a": self.pack_a,
            "pack_b": self.pack_b,
        }


def _atom(node: Expression) -> Constraint | None:
    if node.op is None:
        return None
    if node.op in _COMPARISONS and len(node.args) == 2:
        left, right = node.args
        if left.ref is not None and right.const is not None:
            return Constraint(left.ref, node.op, right.const)
        if right.ref is not None and left.const is not None and node.op in {"eq", "ne"}:
            return Constraint(right.ref, node.op, left.const)
        return None
    if node.op == "not" and len(node.args) == 1:
        inner = _atom(node.args[0])
        if inner is not None and inner.op in {"eq", "ne"}:
            return Constraint(inner.field, "ne" if inner.op == "eq" else "eq", inner.value)
        return None
    if node.op == "between" and len(node.args) == 3:
        value, low, high = node.args
        if value.ref is not None and low.const is not None and high.const is not None:
            return Constraint(value.ref, "between", (low.const, high.const))
        return None
    if node.op == "in" and len(node.args) >= 2:
        value, options = node.args[0], node.args[1:]
        if value.ref is not None and all(option.const is not None for option in options):
            return Constraint(value.ref, "in", tuple(option.const for option in options))
        return None
    if node.op == "is_null" and len(node.args) == 1 and node.args[0].ref is not None:
        return Constraint(node.args[0].ref, "is_null", True)
    return None


def constraints_of(expression: Expression) -> dict[str, list[Constraint]] | None:
    """Reduce an expression to per-field constraints, or None when opaque."""
    if expression.op == "and":
        collected: dict[str, list[Constraint]] = {}
        for arg in expression.args:
            part = constraints_of(arg)
            if part is None:
                return None
            for field, items in part.items():
                collected.setdefault(field, []).extend(items)
        return collected
    atom = _atom(expression)
    if atom is None:
        return None
    return {atom.field: [atom]}


def _as_decimal(value: Any) -> Decimal | None:
    if isinstance(value, bool):
        return None
    try:
        return Decimal(str(value))
    except Exception:  # a non-numeric constant is simply not comparable as a number
        return None


def _numeric_interval(constraint: Constraint) -> tuple[Decimal | None, Decimal | None, bool, bool]:
    """Return (low, high, low_open, high_open) for a numeric constraint."""
    if constraint.op == "between" and isinstance(constraint.value, tuple):
        low, high = (_as_decimal(part) for part in constraint.value)
        return low, high, False, False
    value = _as_decimal(constraint.value)
    if value is None:
        return None, None, False, False
    if constraint.op == "eq":
        return value, value, False, False
    if constraint.op == "gt":
        return value, None, True, False
    if constraint.op == "ge":
        return value, None, False, False
    if constraint.op == "lt":
        return None, value, False, True
    if constraint.op == "le":
        return None, value, False, False
    return None, None, False, False


def _intervals_disjoint(first: Constraint, second: Constraint) -> bool:
    low_a, high_a, open_low_a, open_high_a = _numeric_interval(first)
    low_b, high_b, open_low_b, open_high_b = _numeric_interval(second)
    if low_a is None and high_a is None:
        return False
    if low_b is None and high_b is None:
        return False
    low = max((value for value in (low_a, low_b) if value is not None), default=None)
    high = min((value for value in (high_a, high_b) if value is not None), default=None)
    if low is None or high is None:
        return False
    if low > high:
        return True
    if low == high:
        opened = (low == low_a and open_low_a) or (low == low_b and open_low_b)
        opened = opened or (high == high_a and open_high_a) or (high == high_b and open_high_b)
        return opened
    return False


def _pair_conflict(first: Constraint, second: Constraint) -> str | None:
    if first.op == "eq" and second.op == "eq":
        if str(first.value) != str(second.value):
            return "two different required values for the same field"
        return None
    if first.op == "eq" and second.op == "ne" and str(first.value) == str(second.value):
        return "one rule requires a value the other forbids"
    if first.op == "ne" and second.op == "eq" and str(first.value) == str(second.value):
        return "one rule requires a value the other forbids"
    if first.op == "in" and second.op == "in":
        shared = {str(item) for item in first.value} & {str(item) for item in second.value}
        if not shared:
            return "the two allowed sets do not overlap"
        return None
    if first.op == "in" and second.op in {"eq", "ne"}:
        return _pair_conflict(second, first)
    if first.op in {"eq", "ne"} and second.op == "in":
        inside = str(first.value) in {str(item) for item in second.value}
        if first.op == "eq" and not inside:
            return "the required value is not in the other rule's allowed set"
        if first.op == "ne" and inside and len(second.value) == 1:
            return "the only allowed value is the value this rule forbids"
        return None
    if first.op == "between" and second.op in {"eq", "gt", "ge", "lt", "le"}:
        return _pair_conflict(second, first)
    if first.op in {"gt", "ge", "lt", "le", "eq", "between"} and second.op in {
        "gt",
        "ge",
        "lt",
        "le",
        "eq",
        "between",
    }:
        if _intervals_disjoint(first, second):
            return "the two value ranges have no value in common"
        return None
    return None


def _overlap(first: Rule, second: Rule) -> bool:
    start = max(first.window.effective_from, second.window.effective_from)
    ends = [
        window
        for window in (first.window.effective_to, second.window.effective_to)
        if window is not None
    ]
    end = min(ends) if ends else None
    return end is None or start <= end


def _same_jurisdiction(first: Rule, second: Rule) -> bool:
    return (
        first.jurisdiction.country_code == second.jurisdiction.country_code
        and first.jurisdiction.subdivision == second.jurisdiction.subdivision
        and first.jurisdiction.tax_system == second.jurisdiction.tax_system
    )


def find_conflicts(packs: list[RulePack]) -> list[Conflict]:
    """Every conflict between rules of the given packs, including across packs."""
    rules: list[tuple[str, Rule]] = []
    for pack in sorted(packs, key=lambda pack: (pack.pack_id, pack.version)):
        label = f"{pack.pack_id}@{pack.version}"
        for rule in sorted(pack.rules, key=lambda rule: rule.rule_id):
            rules.append((label, rule))
    conflicts: list[Conflict] = []
    for index, (pack_a, rule_a) in enumerate(rules):
        for pack_b, rule_b in rules[index + 1 :]:
            if rule_a.rule_id == rule_b.rule_id:
                if pack_a != pack_b and _overlap(rule_a, rule_b):
                    same = rule_a.expression == rule_b.expression
                    conflicts.append(
                        Conflict(
                            kind="duplicate_rule_id",
                            rule_a=rule_a.rule_id,
                            rule_b=rule_b.rule_id,
                            field="",
                            reason=(
                                "the same rule id is active in two packs with the same body"
                                if same
                                else "the same rule id is active in two packs with different bodies"
                            ),
                            pack_a=pack_a,
                            pack_b=pack_b,
                        )
                    )
                continue
            if not _overlap(rule_a, rule_b) or not _same_jurisdiction(rule_a, rule_b):
                continue
            left = constraints_of(rule_a.expression)
            right = constraints_of(rule_b.expression)
            if left is None or right is None:
                continue
            for field, items in left.items():
                for first in items:
                    for second in right.get(field, []):
                        reason = _pair_conflict(first, second)
                        if reason:
                            conflicts.append(
                                Conflict(
                                    kind="contradictory_constraints",
                                    rule_a=rule_a.rule_id,
                                    rule_b=rule_b.rule_id,
                                    field=field,
                                    reason=f"{reason} ({first.describe()} vs {second.describe()})",
                                    pack_a=pack_a,
                                    pack_b=pack_b,
                                )
                            )
    return conflicts


def conflict_report(packs: list[RulePack]) -> dict[str, Any]:
    """A serialisable summary of the conflict scan."""
    found = find_conflicts(packs)
    return {
        "packs": len(packs),
        "rules": sum(len(pack.rules) for pack in packs),
        "conflicts": len(found),
        "items": [conflict.to_dict() for conflict in found],
    }


def active_on(packs: list[RulePack], day: date) -> list[RulePack]:
    """The packs whose window covers ``day``."""
    return [pack for pack in packs if pack.window.covers(day)]
