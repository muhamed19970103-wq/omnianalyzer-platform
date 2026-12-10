"""The measured detection rate: planted defects, and the code that must catch them.

The point of this file is not that the checks pass. It is that the number is
produced by a run and can fail: a seed counts only when the expected code fires,
and a control case proves a missed seed is reported as missed instead of being
smoothed away.
"""

from __future__ import annotations

from omni.validation.seeded import (
    DetectionReport,
    Outcome,
    Seed,
    gate_seeds,
    invoice_seeds,
    measure_all,
    measure_gate,
    measure_invoice,
)


class TestThePlantedDefects:
    """Every defect is caught by the code that is supposed to catch it."""

    def test_every_gate_seed_is_caught_by_its_expected_code(self) -> None:
        """Ten planted file defects, ten caught, each by the right code."""
        report = measure_gate()
        assert report.total == len(gate_seeds())
        assert report.missed == ()
        assert report.rate == 1.0

    def test_every_invoice_seed_is_caught_by_its_expected_code(self) -> None:
        """Three planted arithmetic defects, caught by their own codes."""
        report = measure_invoice()
        assert report.total == len(invoice_seeds())
        assert report.missed == ()
        assert report.rate == 1.0

    def test_the_overall_rate_is_the_number_a_report_quotes(self) -> None:
        """One number for the run, with the per-kind breakdown beside it."""
        report = measure_all()
        data = report.as_dict()
        assert data["total"] == len(gate_seeds()) + len(invoice_seeds())
        assert data["caught"] == data["total"]
        assert data["rate"] == 1.0
        assert data["missed"] == []
        assert set(data["per_kind"]) == {
            "money_text",
            "date_junk",
            "duplicate_row",
            "empty_column",
            "duplicate_header",
            "unnamed_header",
            "header_is_data",
            "broken_encoding",
            "wrong_delimiter",
            "empty_file",
            "line_total",
            "lines_sum",
            "tax_amount",
        }
        assert all(value == 1.0 for value in data["per_kind"].values())

    def test_the_arabic_summary_carries_the_measured_number(self) -> None:
        """The sentence a person reads is built from the run, not written by hand."""
        report = measure_all()
        assert "اتزرع" in report.summary_ar()
        assert str(report.total) in report.summary_ar()
        assert "100%" in report.summary_ar()


class TestTheMeasurementCanFail:
    """A rate that cannot go down measures nothing."""

    def test_a_seed_with_the_wrong_expected_code_is_reported_as_missed(self) -> None:
        """The control: the same defect, judged against a code that cannot fire."""
        seeds = [
            Seed(
                kind="control",
                code="OMNI-VAL-999",
                note_ar="كود مش موجود، فالقياس لازم يسجله كخطأ مش متكشف",
                headers=("المنتج", "المبلغ"),
                rows=(("ورق", "غير معروف"),),
            )
        ]
        report = measure_gate(seeds)
        assert report.total == 1
        assert report.caught == 0
        assert report.rate == 0.0
        assert [item.kind for item in report.missed] == ["control"]
        assert report.missed[0].code == "OMNI-VAL-999"
        assert "OMNI-VAL-065" in report.missed[0].fired

    def test_an_empty_run_reports_no_rate_instead_of_one(self) -> None:
        """Nothing planted is not a 100% success."""
        report = DetectionReport()
        assert report.rate == 0.0
        assert report.as_dict()["missed"] == []
        assert "مفيش" in report.summary_ar()

    def test_the_per_kind_rate_is_computed_from_the_outcomes(self) -> None:
        """Two seeds of one kind, one caught: the kind's rate is a half."""
        report = DetectionReport(
            outcomes=(
                Outcome(kind="money_text", code="OMNI-VAL-065", caught=True),
                Outcome(kind="money_text", code="OMNI-VAL-065", caught=False),
                Outcome(kind="date_junk", code="OMNI-VAL-066", caught=True),
            )
        )
        assert report.per_kind()["money_text"] == 0.5
        assert report.per_kind()["date_junk"] == 1.0
        assert abs(report.rate - 2 / 3) < 1e-9
