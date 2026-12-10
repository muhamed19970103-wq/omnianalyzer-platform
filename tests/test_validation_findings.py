"""Findings: a code, a severity, an Arabic sentence, the evidence and the source."""

from __future__ import annotations

import pytest

from omni.core.errors import TAXONOMY, Severity
from omni.normalization.reasons import REASONS
from omni.validation.codes import CODES, NORMALIZATION_CODES, catalogue, spec
from omni.validation.findings import finding, lift, registered_codes, report


class TestOneFinding:
    """A finding carries a code, a severity, the numbers and an Arabic message."""

    def test_a_finding_carries_code_severity_arabic_and_source(self) -> None:
        """A finding with any of those missing cannot be shown or defended."""
        item = finding(
            "OMNI-VAL-030", subject="subtotal", actual="90", expected="100", difference="-10"
        )
        assert item.code == "OMNI-VAL-030"
        assert item.severity is Severity.ERROR
        assert "90" in item.message_ar
        assert "100" in item.message_ar
        assert item.source
        assert item.remediation_ar

    def test_the_evidence_is_kept_verbatim(self) -> None:
        """The report can show the numbers the finding was raised on."""
        item = finding(
            "OMNI-VAL-031",
            subject="line 2",
            line=2,
            quantity="3",
            price="10",
            computed="30",
            written="31",
        )
        assert item.evidence["written"] == "31"
        assert item.evidence["computed"] == "30"

    def test_a_missing_placeholder_stays_visible(self) -> None:
        """A half-filled sentence is a bug the reviewer can see, not a crash."""
        item = finding("OMNI-VAL-030", subject="subtotal")
        assert "{actual}" in item.message_ar

    def test_the_arabic_explanation_carries_the_fix_and_the_source(self) -> None:
        """The paragraph a user reads ends with what to do and where the rule is."""
        item = finding("OMNI-VAL-030", subject="s", actual="1", expected="2", difference="-1")
        text = item.explain_ar()
        assert "ما تفعله" in text
        assert "المصدر" in text

    def test_an_unknown_code_is_refused(self) -> None:
        """An unregistered code would reach a user as a bare number."""
        with pytest.raises(KeyError):
            finding("OMNI-VAL-999", subject="x")


class TestTheReport:
    """The report groups findings, counts them, and writes one Arabic summary."""

    def test_a_report_without_errors_is_acceptable(self) -> None:
        """A warning is something to look at, not something that blocks."""
        warning = finding("OMNI-VAL-026", subject="amount", text="1.234", value="1234")
        assert report("row 1", warning).ok

    def test_an_error_makes_the_report_unacceptable(self) -> None:
        """An error is a value that may not be used."""
        error = finding("OMNI-VAL-020", subject="amount", detail="unreadable")
        assert not report("row 1", error).ok

    def test_the_counts_separate_errors_from_warnings(self) -> None:
        """The user is told how many of each, not one total."""
        items = report(
            "row 1",
            finding("OMNI-VAL-020", subject="a", detail="x"),
            finding("OMNI-VAL-026", subject="b", text="1.234", value="1234"),
        )
        assert len(items.errors) == 1
        assert len(items.warnings) == 1
        assert items.by_code()["OMNI-VAL-020"] == 1

    def test_two_reports_can_be_combined(self) -> None:
        """A run combines the arithmetic report and the identifier report."""
        left = report("row 1", finding("OMNI-VAL-020", subject="a", detail="x"))
        item = finding("OMNI-VAL-030", subject="b", actual="1", expected="2", difference="-1")
        right = report("row 1", item)
        assert len(left.extend(right).findings) == 2

    def test_the_arabic_summary_counts_and_judges(self) -> None:
        """One sentence at the top of the report, in Arabic."""
        items = report("invoice", finding("OMNI-VAL-020", subject="a", detail="x"))
        assert "غير مقبول" in items.arabic_summary()
        assert "1" in items.arabic_summary()


class TestLiftingANormalizationRefusal:
    """A normalization refusal becomes a validation finding without losing its code."""

    def test_a_refusal_becomes_a_finding(self) -> None:
        """The report speaks one language for every refusal."""
        item = lift("OMNI-NRM-010", subject="amount", detail="no digits")
        assert item.code == "OMNI-VAL-020"
        assert "no digits" in item.message_ar

    def test_every_normalization_reason_has_a_finding_code(self) -> None:
        """A refusal with no finding code would vanish from the report."""
        assert set(REASONS) <= set(NORMALIZATION_CODES)

    def test_every_mapped_code_exists(self) -> None:
        """A mapping to a code nobody wrote is a broken report."""
        assert set(NORMALIZATION_CODES.values()) <= set(CODES)

    def test_an_unmapped_refusal_is_refused(self) -> None:
        """A new refusal cannot slip through silently."""
        with pytest.raises(KeyError):
            lift("OMNI-NRM-999", subject="amount")


class TestTheCodeRegistry:
    """Every code used has a spec: severity, Arabic message, remediation and source."""

    def test_the_validation_codes_do_not_collide_with_the_core_taxonomy(self) -> None:
        """Two meanings for one code is a report nobody can read."""
        assert not (set(CODES) & set(TAXONOMY))

    def test_every_code_is_in_the_val_range(self) -> None:
        """The taxonomy reserves VAL for values; a check that drifts breaks filters."""
        for code in registered_codes():
            assert code.startswith("OMNI-VAL-")

    def test_every_code_has_an_arabic_message_and_a_source(self) -> None:
        """Every code a user can meet is explained and sourced."""
        for code in CODES:
            item = spec(code)
            assert item.message_ar
            assert item.source
            assert item.remediation_ar

    def test_the_catalogue_serialises_for_the_appendix(self) -> None:
        """The report appendix lists every code with its Arabic text."""
        rows = catalogue()
        assert len(rows) == len(CODES)
        assert {"code", "severity", "message_ar", "source"} <= set(rows[0])
