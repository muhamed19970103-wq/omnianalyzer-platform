"""Conflicts between the normalization rules, and proof the detector can fire.

The catalogue test in ``test_normalization_rules_catalogue.py`` proves every rule
is documented. This file proves the rules do not contradict each other - and, for
each kind of contradiction the detector claims to find, that it actually finds it
in a set built to contain one.
"""

from __future__ import annotations

import pytest

from omni.normalization.conflicts import (
    KINDS,
    RuleConflict,
    applied_rule_ids,
    assert_no_conflicts,
    conflict_report,
    find_conflicts,
)
from omni.normalization.dates import read_date
from omni.normalization.money import read_money
from omni.normalization.rules import NormalizationRule, all_rules
from omni.validation.checksums import validate_identifier


def _rule(**overrides: object) -> NormalizationRule:
    base: dict[str, object] = {
        "id": "X-T-01",
        "key": "synthetic",
        "scope": "text",
        "title_ar": "قاعدة اختبار",
        "why_ar": "قاعدة مصنوعة للاختبار فقط",
        "source": "tests/test_normalization_conflicts.py",
        "example_before": "أحمد",
        "example_after": "احمد",
    }
    base.update(overrides)
    return NormalizationRule(**base)  # type: ignore[arg-type]


class TestTheRealCatalogue:
    """The thirty rules that ship do not contradict each other."""

    def test_the_real_catalogue_has_no_conflicts(self) -> None:
        """Measured on the shipped catalogue: zero conflicts of every kind."""
        assert find_conflicts() == []

    def test_the_report_counts_every_kind_and_finds_none(self) -> None:
        """The report is data: a count per kind, and the rules it checked."""
        report = conflict_report()
        assert report["rules_checked"] == len(all_rules())
        assert report["conflicts"] == 0
        assert set(report["by_kind"]) == set(KINDS)
        assert all(count == 0 for count in report["by_kind"].values())
        assert report["items"] == []

    def test_the_catalogue_passes_the_guard(self) -> None:
        """The guard a chain runs before it is installed does not raise."""
        assert_no_conflicts()


class TestTheDetectorFires:
    """Each kind of conflict is found in a set built to contain one."""

    def test_a_duplicate_id_is_found(self) -> None:
        """Two rules with one id cannot both be named in a trace."""
        rules = [_rule(), _rule(example_before="ب", example_after="ب")]
        found = find_conflicts(rules, steps=(), display=())
        assert any(item.kind == "duplicate-id" and item.rules == ("X-T-01",) for item in found)

    def test_a_duplicate_key_is_found(self) -> None:
        """Two rules claiming one decision leave the winner undefined."""
        rules = [_rule(), _rule(id="X-T-02")]
        found = find_conflicts(rules, steps=(), display=())
        assert any(item.kind == "duplicate-key" for item in found)

    def test_a_rule_no_reader_runs_is_found(self) -> None:
        """A documented rule nothing applies is a promise the code breaks."""
        rules = [_rule(id="X-T-09", example_before="نص غريب بلا قاعدة")]
        found = find_conflicts(rules, steps=(), display=())
        assert any(item.kind == "unused-rule" and item.rules == ("X-T-09",) for item in found)

    def test_an_example_that_proves_nothing_is_found(self) -> None:
        """A rule that says it changes the display, with an unchanged example."""
        rules = [_rule(example_before="احمد", example_after="احمد")]
        found = find_conflicts(rules, steps=(), display=())
        assert any(item.kind == "empty-example" for item in found)

    def test_an_example_the_chain_does_not_produce_is_found(self) -> None:
        """The example is checked against the chain, not taken on trust."""
        rules = [_rule(example_before="أحمد", example_after="شيء آخر تمامًا")]
        found = find_conflicts(rules, steps=(), display=())
        assert any(item.kind == "example-mismatch" for item in found)

    def test_a_rule_without_a_source_is_found(self) -> None:
        """No source means nothing to check the rule against."""
        rules = [_rule(source="  ")]
        found = find_conflicts(rules, steps=(), display=())
        assert any(item.kind == "missing-source" for item in found)

    def test_two_steps_that_do_not_commute_are_found(self) -> None:
        """Order dependence is the quiet conflict: the value depends on our order."""
        steps = (
            ("X-1", lambda text: text.replace("ا", "ه")),  # noqa: RUF001 - the letters are the test
            ("X-2", lambda text: text.replace("ه", "و")),  # noqa: RUF001 - the letters are the test
        )
        rules = [_rule(example_before="ا", example_after="ه")]  # noqa: RUF001 - letters under test
        found = find_conflicts(rules, steps=steps, display=())
        assert any(
            item.kind == "order-dependent" and item.rules == ("X-1", "X-2") for item in found
        )

    def test_the_guard_raises_with_every_conflict_named(self) -> None:
        """A broken chain fails loudly, with the Arabic sentence that says why."""
        rules = [_rule(example_before="احمد", example_after="احمد")]
        with pytest.raises(ValueError, match="تعارض") as caught:
            assert_no_conflicts(rules, steps=(), display=())
        assert "تعارض" in str(caught.value)
        assert "X-T-01" in str(caught.value)


class TestApplicationIsMeasured:
    """A rule counts as applied only when a reader puts it in a trace."""

    def test_the_iso_check_is_recorded_in_the_money_trace(self) -> None:
        """The ISO 4217 check names itself in the trail the user is shown."""
        reading = read_money("120.50 EGP")
        assert "N-CUR-01" in [step.rule_id for step in reading.trace.steps]

    def test_a_rejected_currency_still_records_the_check(self) -> None:
        """A refusal leaves the same trail, so "why was it refused" has an answer."""
        reading = read_money("120.50", currency="ABC")
        assert "N-CUR-01" in [step.rule_id for step in reading.trace.steps]
        assert reading.code == "OMNI-NRM-011"

    def test_the_hijri_rule_is_recorded_when_it_is_asked_for(self) -> None:
        """The Hijri display rule appears in the trace only when it runs."""
        assert "N-DT-05" not in [step.rule_id for step in read_date("2026-01-02").trace.steps]
        asked = read_date("2026-01-02", with_hijri=True)
        assert "N-DT-05" in [step.rule_id for step in asked.trace.steps]

    def test_an_iban_finding_names_the_rule_that_governs_it(self) -> None:
        """The checksum finding points back at the catalogue rule."""
        report = validate_identifier("iban", "EG380019000500000000263180003")
        assert report.findings
        assert report.findings[0].rule_id == "N-VAL-01"

    def test_the_reader_trail_covers_the_text_rules(self) -> None:
        """The applied set for a real value names the rules that ran on it."""
        ids = applied_rule_ids("أحـمد ١٢٣٪")
        assert {"N-AR-03", "N-AR-04", "N-AR-10", "N-AR-11"} <= ids


class TestTheConflictShape:
    """A conflict is data a report can carry without being retyped."""

    def test_a_conflict_serialises_with_its_arabic_sentence(self) -> None:
        """Kind, rules, the Arabic note and the worked detail."""
        conflict = RuleConflict(
            kind="order-dependent",
            rules=("X-1", "X-2"),
            note_ar="ملاحظة",
            detail="forwards='و' backwards='ه'",  # noqa: RUF001 - letters under test
        )
        data = conflict.to_dict()
        assert data["kind"] == "order-dependent"
        assert data["rules"] == ["X-1", "X-2"]
        assert data["note_ar"] == "ملاحظة"
        assert "backwards" in data["detail"]
