"""P21-37: a rule carries its own source, window, version and reviewer.

The schema already forced a source reference and an effective window on every
rule. What it did not carry was a version and a reviewer, so a rule could only be
signed as part of its pack, and a pack's signature could not be told apart from a
rule's. Both are on the rule now, null by default, and a rule that names nobody
inherits the pack's reviewer rather than inventing one.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

import corpus_rules
from omni.rules.approval import resolved_reviewer, resolved_version
from omni.rules.loader import RulePackError, validate_rule_pack

SIGNED_BY = "م. أحمد الشاذلي — محاسب قانوني"


def sample(*, reviewed_by: str | None = None, rule_fields: dict[str, object] | None = None) -> dict:
    """The sample pack document, with the reviewer the test wants."""
    data = corpus_rules.main_pack()
    data.pop("reviewed_by", None)
    if reviewed_by is not None:
        data["reviewed_by"] = reviewed_by
    if rule_fields:
        data["rules"][0].update(rule_fields)
    return data


class TestTheRuleFields:
    """The two fields, their defaults, and the values they refuse."""

    def test_a_rule_carries_a_version_and_a_reviewer_that_default_to_null(self) -> None:
        """An unsigned rule states that it is unsigned instead of guessing a name."""
        pack = validate_rule_pack(sample())
        for rule in pack.rules:
            assert rule.version is None
            assert rule.reviewed_by is None

    def test_a_rule_keeps_the_version_and_the_reviewer_it_names(self) -> None:
        """A rule signed on its own keeps its own signature and its own version."""
        pack = validate_rule_pack(
            sample(rule_fields={"version": "2.0.1", "reviewed_by": SIGNED_BY})
        )
        assert pack.rules[0].version == "2.0.1"
        assert pack.rules[0].reviewed_by == SIGNED_BY

    def test_a_blank_rule_reviewer_is_refused(self) -> None:
        """A field filled with spaces is a signature nobody gave."""
        with pytest.raises(RulePackError, match="reviewed_by is blank"):
            validate_rule_pack(sample(rule_fields={"reviewed_by": "   "}))

    def test_a_blank_pack_reviewer_is_refused(self) -> None:
        """The pack says the same thing the rule does: a blank name is not a name."""
        with pytest.raises(RulePackError, match="reviewed_by is blank"):
            validate_rule_pack(sample(reviewed_by="  "))


class TestWhatCoversARule:
    """The reviewer and the version that apply when the rule names neither."""

    def test_a_rule_inherits_the_pack_version(self) -> None:
        """A pack version covers the rules that ship inside it."""
        data = corpus_rules.main_pack(version="4.2.0")
        data.pop("reviewed_by", None)
        pack = validate_rule_pack(data)
        assert resolved_version(pack.rules[0], pack) == "4.2.0"

    def test_a_rule_inherits_the_pack_reviewer(self) -> None:
        """A pack signed as a whole signs the rules it shipped with."""
        pack = validate_rule_pack(sample(reviewed_by=SIGNED_BY))
        assert resolved_reviewer(pack.rules[0], pack) == SIGNED_BY

    def test_a_rule_with_its_own_reviewer_is_not_overwritten_by_the_pack(self) -> None:
        """A narrower signature is the more specific fact, so it wins."""
        pack = validate_rule_pack(
            sample(reviewed_by="م. سارة", rule_fields={"reviewed_by": SIGNED_BY})
        )
        assert resolved_reviewer(pack.rules[0], pack) == SIGNED_BY
        assert resolved_reviewer(pack.rules[1], pack) == "م. سارة"
