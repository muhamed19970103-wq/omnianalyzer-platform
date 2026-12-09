"""Pack tests and seeded-error detection rates."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

import corpus_rules
from omni.rules.loader import RulePackError, validate_rule_pack
from omni.rules.quality import evaluate_checks, standard_checks
from omni.rules.testing import (
    detection_rate,
    measure_detection,
    run_pack_tests,
    seed_errors,
)


@pytest.fixture(scope="module")
def pack():
    """The main sample pack."""
    return validate_rule_pack(corpus_rules.main_pack())


class TestPackTests:
    def test_every_shipped_case_passes(self, pack) -> None:
        """A pack behaves as its own test cases say."""
        report = run_pack_tests(pack)
        assert report.passed == 8
        assert report.failed == 0
        assert report.to_dict()["cases"] == 8

    def test_a_wrong_expectation_is_reported(self) -> None:
        """A case whose expectation does not hold fails with its id."""
        data = corpus_rules.main_pack()
        data["rules"][0]["tests"][0]["expect_result"] = False
        broken = validate_rule_pack(data)
        report = run_pack_tests(broken)
        assert report.failed == 1
        assert report.failures()[0].case_id == "rate-ok"

    def test_a_rule_outside_its_pack_window_is_refused(self) -> None:
        """The schema refuses a rule that outlives its pack (guarantee R7)."""
        data = corpus_rules.main_pack()
        data["rules"][2]["window"] = {"effective_from": "2027-01-01", "effective_to": "2027-12-31"}
        with pytest.raises(RulePackError) as error:
            validate_rule_pack(data)
        assert "ends after the pack window" in str(error.value)


class TestSeeding:
    def test_the_truth_list_records_what_was_planted(self) -> None:
        """Every planted error carries the original and the corrupted value."""
        rows = corpus_rules.invoices(8)
        corrupted, planted = seed_errors(rows, corpus_rules.seeded_plan())
        assert len(planted) == 7
        assert corrupted[0]["invoice_no"] is None
        assert planted[0].original == rows[0]["invoice_no"]
        assert planted[0].kind == "missing_value"

    def test_every_planted_kind_is_detected(self) -> None:
        """Each error type is caught at least once, and the rate is reported."""
        measurement = measure_detection(
            standard_checks(), corpus_rules.invoices(8), corpus_rules.seeded_plan()
        )
        assert measurement["injected"] == 7
        assert measurement["detected"] == 7
        assert measurement["overall_rate"] == 1.0
        for kind, bucket in measurement["by_kind"].items():
            assert bucket["rate"] == 1.0, kind
            assert bucket["missed"] == []

    def test_a_shape_only_validator_cannot_catch_a_wrong_number(self) -> None:
        """A well-shaped wrong tax id is not detectable, and that is measured."""
        rows = corpus_rules.invoices(3)
        rows[0]["tax_id"] = "987654321"
        report = evaluate_checks(standard_checks(), rows)
        assert not [v for v in report.violations if v.check_id == "tax_id_valid"]
        planted = seed_errors(rows, [("bad_checksum", 0, "tax_id")])[1]
        rates = detection_rate(planted, report.violations)
        assert rates["bad_checksum"]["detected"] == 0
        assert rates["bad_checksum"]["rate"] == 0.0

    def test_a_partial_plan_reports_the_share_it_caught(self) -> None:
        """A plan that plants only the detectable kinds reports 1.0 for them."""
        plan = [("missing_value", 0, "invoice_no"), ("unknown_code", 1, "currency")]
        measurement = measure_detection(standard_checks(), corpus_rules.invoices(4), plan)
        assert measurement["injected"] == 2
        assert measurement["detected"] == 2
        assert set(measurement["by_kind"]) == {"missing_value", "unknown_code"}
