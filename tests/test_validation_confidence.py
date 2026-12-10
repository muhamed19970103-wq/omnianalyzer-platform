"""The confidence gate: a low or missing score goes to a person, never into a total."""

from __future__ import annotations

from pathlib import Path

import pytest

from omni.validation.confidence import DEFAULT_THRESHOLD, ConfidenceGate


class TestTheDecision:
    """Above the threshold the value is accepted; below it a human decides."""

    def test_a_confident_value_is_accepted(self) -> None:
        """A value above the threshold may be used."""
        decision = ConfidenceGate().decide(field_name="total", confidence=0.98)
        assert decision.accepted
        assert not decision.review

    def test_a_low_confidence_value_goes_to_review(self) -> None:
        """The seventh guarantee: low confidence is flagged, never accepted."""
        decision = ConfidenceGate().decide(field_name="total", confidence=0.4)
        assert not decision.accepted
        assert decision.review
        assert decision.code == "OMNI-VAL-057"

    def test_a_missing_confidence_is_never_accepted(self) -> None:
        """No score is the worst score, not the best one."""
        decision = ConfidenceGate().decide(field_name="total", confidence=None)
        assert not decision.accepted
        assert decision.review
        assert decision.code == "OMNI-VAL-058"

    def test_the_value_on_the_threshold_is_accepted(self) -> None:
        """The boundary is declared, so it has to behave the same way every time."""
        gate = ConfidenceGate(threshold=0.75)
        assert gate.decide(field_name="x", confidence=0.75).accepted

    def test_a_confidence_outside_zero_to_one_is_refused(self) -> None:
        """A score that is not a probability is a bug in the extractor."""
        with pytest.raises(ValueError, match="between 0 and 1"):
            ConfidenceGate().decide(field_name="x", confidence=1.4)

    def test_a_threshold_outside_zero_to_one_is_refused(self) -> None:
        """A gate configured with an impossible threshold never accepts anything."""
        with pytest.raises(ValueError, match="between 0 and 1"):
            ConfidenceGate(threshold=2.0)


class TestTheReport:
    """The report carries the Arabic reason the review screen shows."""

    def test_the_report_carries_the_arabic_reason(self) -> None:
        """The review screen shows why the value is there."""
        result = ConfidenceGate().check(field_name="total", confidence=0.2)
        assert result.ok  # a warning does not block the run
        assert not ConfidenceGate().decide(field_name="total", confidence=0.2).accepted
        assert result.findings
        assert "مراجعة" in result.findings[0].message_ar

    def test_an_accepted_value_produces_no_finding(self) -> None:
        """A confident value is not a finding."""
        assert ConfidenceGate().check(field_name="total", confidence=0.99).findings == ()

    def test_a_batch_is_gated_in_one_call(self) -> None:
        """A run gates every value it read and reports once."""
        result = ConfidenceGate().check_many({"total": 0.99, "vat": 0.5, "iban": None})
        assert len(result.findings) == 2

    def test_the_missing_score_is_a_warning_not_an_error(self) -> None:
        """A value with no score is flagged for review, not thrown away."""
        result = ConfidenceGate().check(field_name="x", confidence=None)
        assert result.ok


class TestTheSharedThreshold:
    """The gate uses the same threshold the extraction review screen uses."""

    def test_the_threshold_matches_the_extraction_review_queue(self) -> None:
        """Two thresholds would make a value acceptable in one layer and suspect in the other."""
        source = Path(__file__).resolve().parents[1] / "src" / "omni" / "extract" / "review.py"
        assert f"DEFAULT_THRESHOLD = {DEFAULT_THRESHOLD}" in source.read_text(encoding="utf-8")
