"""The trace: which rule changed what, chained so the record cannot be rewritten."""

from __future__ import annotations

import json

import pytest

from omni.normalization.text import normalize_arabic_text
from omni.normalization.trace import (
    GENESIS,
    NormalizationTrace,
    TraceBuilder,
    TraceStep,
    static_trace,
    verify_record,
)


class TestTheTraceJoinsUp:
    """Each step's hash chains to the step before it, and the chain verifies."""

    def test_a_trace_that_does_not_join_up_is_refused(self) -> None:
        """A step that starts from a value nobody produced is a broken record."""
        with pytest.raises(ValueError, match="discontinuous"):
            NormalizationTrace(
                original="abc",
                result="abd",
                steps=(TraceStep("N-AR-12", "abc", "abd"), TraceStep("N-AR-12", "xyz", "abd")),
            )

    def test_a_trace_that_ends_elsewhere_is_refused(self) -> None:
        """The result has to be where the last step ended."""
        with pytest.raises(ValueError, match="ends at a value"):
            NormalizationTrace(
                original="abc",
                result="zzz",
                steps=(TraceStep("N-AR-12", "abc", "abd"),),
            )

    def test_a_builder_produces_a_consistent_trace(self) -> None:
        """The builder is the only way the pipeline writes a trace."""
        builder = TraceBuilder("أحمد")
        builder.apply("N-AR-05", lambda text: text.replace("أ", "ا"))  # noqa: RUF001 - the Arabic characters are the input under test
        trace = builder.finish()
        assert trace.original == "أحمد"
        assert trace.result == "احمد"


class TestWhatTheTraceSays:
    """A step records the rule, the two values and the reason, so a reader can follow it."""

    def test_the_trace_names_every_rule_that_changed_the_value(self) -> None:
        """A user asking why a name changed gets the rules, not a shrug."""
        trace = normalize_arabic_text("مُحَمَّد").trace
        assert "N-AR-04" in trace.applied
        assert trace.changed

    def test_a_rule_that_ran_and_changed_nothing_is_still_listed(self) -> None:
        """The reader can see which rules were considered, not only which fired."""
        trace = normalize_arabic_text("محمد").trace
        assert trace.applied == ()
        assert "N-AR-05" in trace.considered
        assert not trace.changed

    def test_an_unchanged_value_says_so_in_arabic(self) -> None:
        """Silence is not an explanation; the sentence has to say nothing changed."""
        text = normalize_arabic_text("محمد").explain_ar()
        assert "لم تغيّر" in text

    def test_the_explanation_names_the_rule_and_the_change(self) -> None:
        """One Arabic line per changed rule, with both spellings in it."""
        text = normalize_arabic_text("أحمد").explain_ar()
        assert "N-AR-05" in text
        assert "أحمد" in text
        assert "احمد" in text


class TestTheChain:
    """A trace that was edited, reordered or spliced stops verifying."""

    def test_each_step_is_chained_to_the_one_before_it(self) -> None:
        """Two traces of the same value have the same head; a different path does not."""
        first = normalize_arabic_text("أحمد").trace
        second = normalize_arabic_text("أحمد").trace
        assert first.head() == second.head()
        assert first.head() != GENESIS

    def test_the_head_changes_when_a_step_changes(self) -> None:
        """The head is the fingerprint of the path, not of the result."""
        one = normalize_arabic_text("أحمد").trace
        other = normalize_arabic_text("إحمد").trace
        assert one.result == other.result
        assert one.head() != other.head()

    def test_a_serialised_trace_verifies_against_its_head(self) -> None:
        """A saved trace can be proven unchanged months later."""
        record = normalize_arabic_text("مُحَمَّد").trace.to_dict()
        assert verify_record(record)

    def test_a_tampered_trace_does_not_verify(self) -> None:
        """Editing the record after the fact is what the chain is for."""
        record = normalize_arabic_text("مُحَمَّد").trace.to_dict()
        record["steps"][0]["after"] = "شيء آخر"
        assert not verify_record(record)

    def test_a_dropped_step_does_not_verify(self) -> None:
        """Removing a step changes the chain, so it is visible."""
        record = normalize_arabic_text("مُحَمَّد").trace.to_dict()
        record["steps"] = record["steps"][1:]
        assert not verify_record(record)

    def test_the_trace_serialises_with_arabic_readable(self) -> None:
        """The report carries the Arabic, not escapes."""
        text = normalize_arabic_text("أحمد").trace.to_json()
        assert "احمد" in text
        assert json.loads(text)["result"] == "احمد"


class TestAReadingWithoutARewrite:
    """A value that did not change still gets a step that says it did not change."""

    def test_a_static_trace_records_a_decision_that_changed_no_characters(self) -> None:
        """A reading rule still has to leave a trace."""
        trace = static_trace("EGP", "EGP", ("N-CUR-01",))
        assert trace.result == "EGP"
        assert trace.applied == ()
        assert trace.considered == ("N-CUR-01",)
