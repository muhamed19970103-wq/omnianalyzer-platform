"""P21-37 and P21-38: who reviewed a rule, and what an unreviewed result says.

A rule nobody has signed still runs, because refusing to run it would hide the
number instead of labelling it. What must not happen is a number that reached a
client with nothing on it saying no professional approved it. These tests pin
the label at every level it can escape through: the single outcome, the pack
summary, the record report, and the words themselves.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).parent))

import corpus_rules
from omni.rules.approval import (
    NOT_APPROVED_AR,
    NOT_APPROVED_EN,
    ApprovalState,
    approval_flag,
    approval_of,
)
from omni.rules.engine import RecordReport, evaluate_pack, evaluate_packs, evaluate_rule
from omni.rules.loader import validate_rule_pack
from omni.rules.models import RulePack

DAY = corpus_rules.evaluation_date()
RECORD: dict[str, Any] = corpus_rules.invoices(1)[0]
SIGNED_BY = "م. أحمد الشاذلي — محاسب قانوني"


def pack_of(
    *, reviewed_by: str | None = None, rule_fields: dict[str, Any] | None = None
) -> RulePack:
    """The sample pack, with the reviewer the test wants and nothing else changed."""
    data = corpus_rules.main_pack()
    data.pop("reviewed_by", None)
    if reviewed_by is not None:
        data["reviewed_by"] = reviewed_by
    if rule_fields:
        data["rules"][0].update(rule_fields)
    return validate_rule_pack(data)


class TestTheWords:
    """The two sentences a result carries, and the state behind them."""

    def test_an_absent_reviewer_is_unreviewed(self) -> None:
        """No name is no approval."""
        assert approval_of(None) is ApprovalState.UNREVIEWED

    def test_a_name_of_spaces_is_not_a_signature(self) -> None:
        """A field filled with spaces was not signed by anyone."""
        assert approval_of("   ") is ApprovalState.UNREVIEWED

    def test_a_name_is_a_review(self) -> None:
        """Any real name counts as a review; who may sign is the owner's rule, not ours."""
        assert approval_of(SIGNED_BY) is ApprovalState.REVIEWED

    def test_the_flag_is_written_in_both_languages(self) -> None:
        """The report prints Arabic and English, so the label has both."""
        assert approval_flag(ApprovalState.UNREVIEWED, lang="ar") == NOT_APPROVED_AR
        assert approval_flag(ApprovalState.UNREVIEWED, lang="en") == NOT_APPROVED_EN

    def test_an_approved_rule_says_nothing(self) -> None:
        """An approved result carries no label: a line on every page stops being read."""
        assert approval_flag(ApprovalState.REVIEWED, lang="ar") == ""
        assert approval_flag(ApprovalState.REVIEWED, lang="en") == ""

    def test_the_short_text_is_the_constant_letter_for_letter(self) -> None:
        """With no pack named, the words are the constant itself, not a copy of it."""
        assert approval_flag(ApprovalState.UNREVIEWED) == NOT_APPROVED_AR
        assert approval_flag(ApprovalState.UNREVIEWED, lang="en") == NOT_APPROVED_EN
        assert approval_flag(ApprovalState.UNREVIEWED, packs=()) == NOT_APPROVED_AR
        assert approval_flag(ApprovalState.UNREVIEWED, packs=("  ",)) == NOT_APPROVED_AR

    def test_naming_packs_extends_the_same_sentence_and_never_adds_a_second(self) -> None:
        """The pack names ride on the one sentence, so two layers cannot word it twice."""
        text = approval_flag(ApprovalState.UNREVIEWED, packs=("eg-vat", "eg-wht"))
        assert text.startswith(NOT_APPROVED_AR)
        assert text.count(NOT_APPROVED_AR) == 1
        assert "eg-vat" in text
        assert "eg-wht" in text
        english = approval_flag(ApprovalState.UNREVIEWED, lang="en", packs=("eg-vat",))
        assert english.startswith(NOT_APPROVED_EN)
        assert english.count(NOT_APPROVED_EN) == 1
        assert "eg-vat" in english

    def test_an_approved_state_names_no_pack(self) -> None:
        """Nothing is printed when there is nothing to say, packs or no packs."""
        assert approval_flag(ApprovalState.REVIEWED, packs=("eg-vat",)) == ""

    def test_a_third_language_is_refused(self) -> None:
        """The product writes Arabic and English; it does not guess a third."""
        with pytest.raises(ValueError, match="lang must be one of"):
            approval_flag(ApprovalState.UNREVIEWED, lang="fr")


class TestOneRule:
    """The outcome of a single rule carries its own approval state."""

    def test_an_unsigned_rule_marks_its_result_not_approved(self) -> None:
        """The result of a rule with no reviewer says so, in Arabic and in English."""
        pack = pack_of()
        outcome = evaluate_rule(pack.rules[0], RECORD, on_date=DAY, jurisdiction=pack.jurisdiction)
        assert outcome.approval is ApprovalState.UNREVIEWED
        assert outcome.is_approved is False
        assert outcome.approval_flag == NOT_APPROVED_AR
        assert outcome.to_dict()["approval_flag_en"] == NOT_APPROVED_EN

    def test_a_signed_rule_marks_its_result_approved(self) -> None:
        """A reviewer name reaches the outcome, with the version that produced it."""
        pack = pack_of()
        outcome = evaluate_rule(
            pack.rules[0],
            RECORD,
            on_date=DAY,
            jurisdiction=pack.jurisdiction,
            reviewed_by=SIGNED_BY,
            rule_version="3.1.0",
        )
        assert outcome.approval is ApprovalState.REVIEWED
        assert outcome.is_approved is True
        assert outcome.approval_flag == ""
        assert outcome.rule_version == "3.1.0"
        assert outcome.reviewed_by == SIGNED_BY
        assert outcome.to_dict()["approval"] == "reviewed"

    def test_a_result_that_could_not_be_evaluated_still_carries_the_state(self) -> None:
        """An error is a result too: the reader still sees that no one approved the rule."""
        pack = pack_of()
        outcome = evaluate_rule(pack.rules[0], {}, on_date=DAY, jurisdiction=pack.jurisdiction)
        assert outcome.status == "error"
        assert outcome.approval is ApprovalState.UNREVIEWED
        assert outcome.approval_flag == NOT_APPROVED_AR
        payload = outcome.to_dict()
        assert payload["approval"] == "unreviewed"
        assert payload["reviewed_by"] is None

    def test_every_single_result_carries_the_state_whatever_its_status(self) -> None:
        """No result of a pack escapes unlabelled: each one carries the four fields."""
        pack = pack_of()
        statuses = set()
        later = DAY.replace(year=DAY.year + 5)
        for record, day in ((RECORD, DAY), ({}, DAY), (RECORD, later)):
            for outcome in evaluate_pack(pack, record, on_date=day).outcomes:
                statuses.add(outcome.status)
                payload = outcome.to_dict()
                assert payload["approval"] in {"reviewed", "unreviewed"}
                assert "approval_flag" in payload
                assert "approval_flag_en" in payload
                assert "reviewed_by" in payload
                assert "rule_version" in payload
        assert {"passed", "error", "skipped"} <= statuses

    def test_a_rule_out_of_force_still_carries_the_state(self) -> None:
        """A skipped rule is still a rule of an unreviewed pack; the label does not vanish."""
        pack = pack_of()
        outcome = evaluate_rule(
            pack.rules[0],
            RECORD,
            on_date=DAY.replace(year=DAY.year + 5),
            jurisdiction=pack.jurisdiction,
        )
        assert outcome.status == "skipped"
        assert outcome.approval is ApprovalState.UNREVIEWED
        assert outcome.approval_flag == NOT_APPROVED_AR


class TestThePack:
    """The pack's own reviewer, and the rule that names a narrower one."""

    def test_every_result_of_an_unsigned_pack_is_unreviewed(self) -> None:
        """No pack reviewer means no reviewed result, for every rule in the pack."""
        pack = pack_of()
        evaluation = evaluate_pack(pack, RECORD, on_date=DAY)
        assert evaluation.unreviewed_rules == len(pack.rules)
        assert evaluation.approval is ApprovalState.UNREVIEWED
        assert evaluation.is_approved is False
        assert evaluation.approval_flag == NOT_APPROVED_AR
        assert evaluation.summary()["approval"] == "unreviewed"
        assert evaluation.summary()["unreviewed_rules"] == len(pack.rules)

    def test_a_signed_pack_leaves_nothing_flagged(self) -> None:
        """A pack a professional signed marks no result, and counts none."""
        pack = pack_of(reviewed_by=SIGNED_BY)
        evaluation = evaluate_pack(pack, RECORD, on_date=DAY)
        assert evaluation.unreviewed_rules == 0
        assert evaluation.approval is ApprovalState.REVIEWED
        assert evaluation.approval_flag == ""
        assert evaluation.summary()["reviewed_by"] == SIGNED_BY
        assert evaluation.summary()["approval_flag"] == ""

    def test_a_rule_keeps_its_own_reviewer_over_the_pack(self) -> None:
        """A rule signed by name stays signed, and the rest of the pack stays unreviewed."""
        pack = pack_of(rule_fields={"reviewed_by": SIGNED_BY, "version": "2.0.1"})
        evaluation = evaluate_pack(pack, RECORD, on_date=DAY)
        signed = [o for o in evaluation.outcomes if o.rule_id == "VAT-EG-RATE-14"]
        assert len(signed) == 1
        assert signed[0].is_approved is True
        assert signed[0].rule_version == "2.0.1"
        assert signed[0].reviewed_by == SIGNED_BY
        assert evaluation.unreviewed_rules == len(pack.rules) - 1


class TestTheReport:
    """The record report is what a reader receives; it counts the unreviewed rules."""

    def test_the_report_counts_the_unreviewed_rules(self) -> None:
        """A reader of the report can see how many rules produced its numbers unapproved."""
        pack = pack_of()
        report = RecordReport(evaluations=tuple(evaluate_packs([pack], RECORD, on_date=DAY)))
        payload = report.to_dict()
        assert payload["unreviewed_rules"] == len(pack.rules)
        assert payload["approval_flag"] == NOT_APPROVED_AR
        assert payload["packs"][0]["approval_flag"] == NOT_APPROVED_AR

    def test_a_report_from_signed_packs_carries_no_flag(self) -> None:
        """Nothing is printed when there is nothing to say."""
        pack = pack_of(reviewed_by=SIGNED_BY)
        report = RecordReport(evaluations=tuple(evaluate_packs([pack], RECORD, on_date=DAY)))
        payload = report.to_dict()
        assert payload["unreviewed_rules"] == 0
        assert payload["approval_flag"] == ""
