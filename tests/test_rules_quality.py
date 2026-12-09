"""Tests for the data-quality library and the schema contracts."""

from __future__ import annotations

import sys
from decimal import Decimal
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

import corpus_rules
import corpus_tabular
from omni.readers.tabular import parquet_schema
from omni.rules.contracts import (
    ColumnContract,
    ContractError,
    TableContract,
    check_contract,
    check_rows,
    check_schema,
    contract_from_schema,
    dtype_for_arrow,
)
from omni.rules.models import Rule
from omni.rules.quality import (
    QualityCheck,
    as_rule,
    evaluate_checks,
    policy_source,
    standard_checks,
)


class TestStandardChecks:
    def test_clean_rows_have_no_violations(self) -> None:
        """A clean dataset passes every standard check."""
        report = evaluate_checks(standard_checks(), corpus_rules.invoices(8))
        assert report.violations == ()
        assert report.errors == ()
        assert report.rows == 8
        assert report.checks == len(standard_checks())

    def test_a_missing_value_is_caught(self) -> None:
        """A required field that is empty is a violation."""
        rows = corpus_rules.invoices(3)
        rows[0]["invoice_no"] = None
        report = evaluate_checks(standard_checks(), rows)
        assert [(v.check_id, v.row_index, v.field_name) for v in report.violations] == [
            ("invoice_no_present", 0, "invoice_no")
        ]

    def test_a_duplicate_key_is_caught(self) -> None:
        """Two rows with the same key are a violation on the second row."""
        rows = corpus_rules.invoices(3)
        rows[2]["invoice_no"] = rows[0]["invoice_no"]
        report = evaluate_checks(standard_checks(), rows)
        assert ("invoice_no_unique", 2) in {(v.check_id, v.row_index) for v in report.violations}

    def test_a_negative_total_is_caught(self) -> None:
        """A value below the published minimum is a violation."""
        rows = corpus_rules.invoices(2)
        rows[1]["total"] = "-5.00"
        report = evaluate_checks(standard_checks(), rows)
        assert any(v.check_id == "total_positive" and v.row_index == 1 for v in report.violations)

    def test_a_wrong_sum_is_caught(self) -> None:
        """A total that is not the sum of its parts is a violation."""
        rows = corpus_rules.invoices(2)
        rows[0]["total"] = "9999.00"
        report = evaluate_checks(standard_checks(), rows)
        assert any(v.check_id == "total_equals_lines" for v in report.violations)

    def test_an_unknown_currency_is_caught(self) -> None:
        """A code outside the allowed set is a violation."""
        rows = corpus_rules.invoices(2)
        rows[0]["currency"] = "XYZ"
        report = evaluate_checks(standard_checks(), rows)
        assert any(v.check_id == "currency_known" for v in report.violations)

    def test_a_date_out_of_order_is_caught(self) -> None:
        """An issue date after its due date is a violation."""
        rows = corpus_rules.invoices(2)
        rows[0]["issue_date"] = "2026-12-31"
        rows[0]["due_date"] = "2026-01-01"
        report = evaluate_checks(standard_checks(), rows)
        assert any(v.check_id == "issue_before_due" for v in report.violations)

    def test_a_bad_iban_is_caught(self) -> None:
        """A checksum failure is a violation with the validator's reason."""
        rows = corpus_rules.invoices(2)
        rows[0]["iban"] = "EG380019000500000000263180003"
        report = evaluate_checks(standard_checks(), rows)
        violations = [v for v in report.violations if v.check_id == "iban_valid"]
        assert violations
        assert "mod-97" in violations[0].detail

    def test_every_check_carries_the_policy_source(self) -> None:
        """Each check cites the published policy, whose text is hashed."""
        for check in standard_checks():
            assert check.source_ref == policy_source().source_id
        assert len(policy_source().document_sha256) == 64


class TestQualityRules:
    def test_a_check_converts_to_a_valid_rule(self) -> None:
        """The expression-shaped checks become rules the engine accepts."""
        check = QualityCheck(
            check_id="total_positive",
            kind="range",
            fields=("total",),
            params={"min": "0"},
            message_ar="الإجمالي موجب",
            message_en="the total is positive",
        )
        rule = as_rule(check, sample={"total": "10"})
        assert isinstance(rule, Rule)
        assert rule.rule_id.startswith("DQ-")
        assert rule.source_refs == [policy_source().source_id]

    def test_a_dataset_check_has_no_expression_form(self) -> None:
        """A uniqueness check needs the whole dataset, so it stays a dataset check."""
        check = QualityCheck(check_id="uniq", kind="unique", fields=("invoice_no",))
        with pytest.raises(ValueError, match="has no expression form"):
            as_rule(check)


@pytest.fixture(scope="module")
def schema(tmp_path_factory: pytest.TempPathFactory):
    """A real Parquet schema from the generated corpus."""
    paths = corpus_tabular.build(tmp_path_factory.mktemp("contracts"), big_rows=10)
    return parquet_schema(paths["parquet"])


class TestContracts:
    def test_a_contract_built_from_a_schema_matches_it(self, schema) -> None:
        """A contract derived from the file describes the file."""
        contract = contract_from_schema(schema, name="transactions")
        assert check_schema(contract, schema) == []
        assert contract.column("amount").dtype == "money"

    def test_a_changed_type_is_named(
        self, schema, tmp_path_factory: pytest.TempPathFactory
    ) -> None:
        """A different Arrow type is a drift the report names."""
        paths = corpus_tabular.build(tmp_path_factory.mktemp("contracts2"), big_rows=10)
        drifted = parquet_schema(paths["parquet_drift"])
        contract = contract_from_schema(schema, name="transactions")
        kinds = {(drift.kind, drift.column) for drift in check_schema(contract, drifted)}
        assert ("type_changed", "amount") in kinds
        assert ("missing_column", "note") in kinds
        assert ("extra_column", "source") in kinds

    def test_rows_are_checked_against_the_contract(self) -> None:
        """Row checks catch missing, out-of-range and badly shaped values."""
        contract = TableContract(
            name="invoices",
            columns=(
                ColumnContract("invoice_no", "text", required=True, pattern=r"INV-\d{4}"),
                ColumnContract("total", "money", min_value=Decimal("0"), max_value=Decimal("1000")),
                ColumnContract("currency", "text", allowed=("EGP", "USD")),
            ),
        )
        rows = [
            {"invoice_no": "INV-0001", "total": "100.00", "currency": "EGP"},
            {"invoice_no": "BAD", "total": "-1", "currency": "SAR"},
            {"invoice_no": None, "total": "5000", "currency": "EGP"},
        ]
        violations = check_rows(contract, rows)
        reasons = {(v.row_index, v.column, v.reason) for v in violations}
        assert (1, "invoice_no", "value does not match the pattern") in reasons
        assert (1, "total", "-1 is below 0") in reasons
        assert (1, "currency", "'SAR' is not an allowed value") in reasons
        assert (2, "invoice_no", "required value is missing") in reasons
        assert (2, "total", "5000 is above 1000") in reasons

    def test_the_report_says_whether_the_contract_held(self, schema) -> None:
        """A clean contract reports ok, a broken one does not."""
        contract = contract_from_schema(schema, name="transactions")
        rows = [{"id": 1, "amount": "1.00", "booked_on": "2026-01-02", "note": None}]
        assert check_contract(contract, schema=schema, rows=rows).ok
        broken = TableContract(
            name="transactions",
            columns=(ColumnContract("amount", "money", max_value=Decimal("0")),),
        )
        assert not check_contract(broken, rows=rows).ok

    def test_an_unknown_arrow_type_is_reported(self) -> None:
        """A type with no contract equivalent is a typed error."""
        with pytest.raises(ContractError):
            dtype_for_arrow("binary")
