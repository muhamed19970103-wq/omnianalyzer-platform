"""Tests for conflict detection between rules and between packs."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

import corpus_rules
from omni.rules.conflicts import conflict_report, constraints_of, find_conflicts
from omni.rules.loader import validate_rule_pack
from omni.rules.models import Expression


@pytest.fixture(scope="module")
def packs() -> list:
    """The three sample packs."""
    return [
        validate_rule_pack(corpus_rules.main_pack()),
        validate_rule_pack(corpus_rules.conflict_pack()),
        validate_rule_pack(corpus_rules.cap_pack()),
    ]


class TestConstraintExtraction:
    def test_a_comparison_becomes_a_constraint(self) -> None:
        """A field-vs-constant comparison reduces to one constraint."""
        expression = Expression(op="eq", args=[Expression(ref="currency"), Expression(const="USD")])
        extracted = constraints_of(expression)
        assert extracted is not None
        assert extracted["currency"][0].op == "eq"

    def test_arithmetic_is_opaque_not_guessed(self) -> None:
        """A constraint hidden inside arithmetic is not guessed at."""
        expression = Expression(
            op="eq",
            args=[
                Expression(ref="tax"),
                Expression(
                    op="round",
                    args=[
                        Expression(
                            op="mul", args=[Expression(ref="subtotal"), Expression(const="0.14")]
                        ),
                        Expression(const="2"),
                    ],
                ),
            ],
        )
        assert constraints_of(expression) is None


class TestConflicts:
    def test_the_main_pack_alone_has_no_conflicts(self, packs: list) -> None:
        """A coherent pack reports no conflicts."""
        assert find_conflicts([packs[0]]) == []

    def test_disjoint_allowed_sets_conflict(self, packs: list) -> None:
        """Two rules with non-overlapping allowed sets conflict."""
        conflicts = find_conflicts([packs[0], packs[1]])
        pairs = {(conflict.rule_a, conflict.rule_b) for conflict in conflicts}
        assert ("INV-EG-CURRENCY-01", "INV-EG-CURRENCY-SAR") in pairs

    def test_a_compatible_rule_is_not_flagged(self, packs: list) -> None:
        """A rule whose value is inside the other's set is not a conflict."""
        conflicts = find_conflicts([packs[0], packs[1]])
        pairs = {(conflict.rule_a, conflict.rule_b) for conflict in conflicts}
        assert ("INV-EG-CURRENCY-01", "INV-EG-CURRENCY-USD") not in pairs

    def test_disjoint_ranges_conflict(self, packs: list) -> None:
        """A lower bound above the other rule's upper bound is a conflict."""
        conflicts = find_conflicts([packs[1], packs[2]])
        assert any(
            conflict.field == "total" and conflict.kind == "contradictory_constraints"
            for conflict in conflicts
        )

    def test_the_report_counts_every_conflict(self, packs: list) -> None:
        """The report counts match the items and every item has a reason."""
        report = conflict_report(packs)
        assert report["conflicts"] == len(report["items"])
        assert report["rules"] == sum(len(pack.rules) for pack in packs)
        assert all(item["reason"] for item in report["items"])

    def test_the_same_rule_id_in_two_packs_is_a_conflict(self) -> None:
        """The same rule id active twice is reported."""
        first = validate_rule_pack(corpus_rules.main_pack())
        changed = corpus_rules.main_pack(
            rules=[
                corpus_rules.rate_rule("0.15"),
                corpus_rules.total_rule(),
                corpus_rules.date_rule(),
                corpus_rules.currency_rule(),
            ],
            version="1.1.0",
        )
        second = validate_rule_pack(changed)
        conflicts = find_conflicts([first, second])
        assert any(
            conflict.kind == "duplicate_rule_id" and conflict.rule_a == "VAT-EG-RATE-14"
            for conflict in conflicts
        )

    def test_rules_in_different_windows_do_not_conflict(self) -> None:
        """Rules that never overlap in time do not conflict."""
        late = corpus_rules.conflict_pack()
        late["window"] = {"effective_from": "2027-01-01", "effective_to": "2027-12-31"}
        for rule in late["rules"]:
            rule["window"] = {"effective_from": "2027-01-01", "effective_to": "2027-12-31"}
        late_pack = validate_rule_pack(late)
        conflicts = find_conflicts([validate_rule_pack(corpus_rules.main_pack()), late_pack])
        assert [conflict for conflict in conflicts if conflict.pack_a != conflict.pack_b] == []
