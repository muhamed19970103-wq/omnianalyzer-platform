"""Tests for classification, e-invoice validation and risk scoring."""

from __future__ import annotations

from decimal import Decimal

import pytest

from omni.fiscal.classify import UNCLASSIFIED, classify, load_rules
from omni.fiscal.einvoice import validate_invoice
from omni.fiscal.risk import load_rules as load_risk_rules
from omni.fiscal.risk import score
from omni.fiscal.settings import MoneySettings


class TestClassify:
    """A line is classified by a declared rule, or stays unclassified."""

    def _rules(self) -> tuple:
        return load_rules(
            [
                {"rule_id": "rent", "category": "إيجار", "keywords": ["إيجار"]},
                {"rule_id": "fuel", "category": "وقود", "keywords": ["بنزين", "سولار"]},
                {
                    "rule_id": "big-office",
                    "category": "مصروف إداري كبير",
                    "min_amount": "50000",
                    "accounts": ["6100"],
                },
            ]
        )

    def test_keyword_rule(self) -> None:
        """A line mentioning إيجار is classified as rent by the first rule."""
        report = classify(
            [{"description": "إيجار مكتب يناير", "amount": "30000", "account": "6100"}],
            self._rules(),
        )
        assert report["lines"][0]["category"] == "إيجار"
        assert report["lines"][0]["rule_id"] == "rent"

    def test_second_keyword(self) -> None:
        """بنزين matches the fuel rule."""
        report = classify(
            [{"description": "بنزين سيارة", "amount": "1200", "account": "6200"}], self._rules()
        )
        assert report["lines"][0]["category"] == "وقود"

    def test_amount_and_account_rule(self) -> None:
        """A 60,000 line on account 6100 matches the amount rule."""
        report = classify(
            [{"description": "خدمات", "amount": "60000", "account": "6100"}], self._rules()
        )
        assert report["lines"][0]["category"] == "مصروف إداري كبير"

    def test_unmatched_stays_unclassified(self) -> None:
        """A line no rule matches is reported as unclassified with its reason."""
        report = classify(
            [{"description": "متنوع", "amount": "10", "account": "9999"}], self._rules()
        )
        assert report["lines"][0]["category"] == UNCLASSIFIED
        assert report["unclassified"] == 1
        assert "لم تطابق أي قاعدة" in report["lines"][0]["reason_ar"]

    def test_totals_per_category(self) -> None:
        """Two rent lines of 30,000 and 20,000 total 50,000."""
        lines = [
            {"description": "إيجار يناير", "amount": "30000", "account": "6100"},
            {"description": "إيجار فبراير", "amount": "20000", "account": "6100"},
        ]
        report = classify(lines, self._rules())
        assert report["totals"]["إيجار"] == "50000"

    def test_duplicate_rule_id_is_refused(self) -> None:
        """Two rules with one id is a config defect."""
        with pytest.raises(ValueError, match="duplicate rule_id"):
            load_rules([{"rule_id": "a", "category": "x"}, {"rule_id": "a", "category": "y"}])

    def test_rule_without_category_is_refused(self) -> None:
        """A rule that assigns nothing is refused."""
        with pytest.raises(ValueError, match="needs both rule_id and category"):
            load_rules([{"rule_id": "a"}])


def _invoice() -> dict:
    return {
        "invoice_number": "INV-2026-0001",
        "issue_date": "2026-01-15",
        "seller_trn": "123456789",
        "buyer_trn": "987654321",
        "lines": [{"net": "1000.00"}, {"net": "500.00"}],
        "total": "1710.00",
    }


class TestEInvoice:
    """The validator proves the arithmetic and says the TRN check is shape only."""

    def test_valid_invoice(self) -> None:
        """1,500 net at 14% is 210 tax and 1,710 total, which matches."""
        report = validate_invoice(_invoice(), vat_rate="0.14")
        assert report.is_valid
        assert report.net == Decimal("1500.00")
        assert report.vat == Decimal("210.00")
        assert report.total == Decimal("1710.00")

    def test_trn_note_says_shape_only(self) -> None:
        """A passing TRN is reported as shape-valid, not as verified."""
        report = validate_invoice(_invoice(), vat_rate="0.14")
        assert "صحيح الشكل فقط" in report.trn_note_ar

    def test_bad_trn_is_an_issue(self) -> None:
        """A five-digit TRN fails and is named as the field."""
        invoice = _invoice()
        invoice["seller_trn"] = "12345"
        report = validate_invoice(invoice, vat_rate="0.14")
        assert not report.is_valid
        assert report.issues[0].field == "seller_trn"

    def test_total_mismatch_carries_the_difference(self) -> None:
        """A total of 1,700 against a computed 1,710 reports 10.00."""
        invoice = _invoice()
        invoice["total"] = "1700.00"
        report = validate_invoice(invoice, vat_rate="0.14")
        assert not report.is_valid
        assert "10.00" in report.issues[-1].message_ar

    def test_missing_field_is_named(self) -> None:
        """A missing invoice number is reported as that field."""
        invoice = _invoice()
        del invoice["invoice_number"]
        report = validate_invoice(invoice, vat_rate="0.14")
        assert any(issue.field == "invoice_number" for issue in report.issues)

    def test_bad_date_is_reported(self) -> None:
        """A date that is not YYYY-MM-DD is reported."""
        invoice = _invoice()
        invoice["issue_date"] = "15/01/2026"
        report = validate_invoice(invoice, vat_rate="0.14")
        assert any(issue.code == "bad_date" for issue in report.issues)

    def test_line_vat_mismatch_is_reported(self) -> None:
        """A line stating 100 tax where 140 is due is reported per line."""
        invoice = _invoice()
        invoice["lines"] = [{"net": "1000.00", "vat": "100.00"}]
        invoice["total"] = "1100.00"
        report = validate_invoice(invoice, vat_rate="0.14")
        assert any(issue.code == "line_vat_mismatch" for issue in report.issues)


class TestRisk:
    """The score is the sum of declared weights, and every rule is visible."""

    def _rules(self) -> tuple:
        return load_risk_rules(
            [
                {
                    "rule_id": "big",
                    "field": "amount",
                    "op": "gt",
                    "value": "10000",
                    "weight": "6",
                    "reason_ar": "مبلغ كبير",
                },
                {
                    "rule_id": "late",
                    "field": "days_overdue",
                    "op": "gt",
                    "value": "30",
                    "weight": "5",
                    "reason_ar": "تأخر السداد",
                },
                {
                    "rule_id": "related",
                    "field": "description",
                    "op": "contains",
                    "value": "مرتبط",
                    "weight": "4",
                    "reason_ar": "طرف مرتبط",
                },
            ]
        )

    def test_known_score(self) -> None:
        """20,000 and a related-party description scores 6 + 4 = 10, band مرتفع."""
        item = {"amount": "20000", "days_overdue": "10", "description": "شركة مرتبطة"}
        report = score("INV-1", item, self._rules())
        assert report.score == Decimal("10")
        assert report.band == "مرتفع"
        assert {entry["rule_id"] for entry in report.fired} == {"big", "related"}

    def test_quiet_rules_are_reported(self) -> None:
        """The rule that did not fire is listed with a zero contribution."""
        item = {"amount": "20000", "days_overdue": "10", "description": "عادي"}
        report = score("INV-2", item, self._rules())
        assert [entry["rule_id"] for entry in report.quiet] == ["late", "related"]
        assert report.score == Decimal("6")

    def test_zero_score_band(self) -> None:
        """An item that fires nothing scores zero and sits in the lowest band."""
        item = {"amount": "10", "days_overdue": "0", "description": "عادي"}
        report = score("INV-3", item, self._rules())
        assert report.score == Decimal("0")
        assert report.band == "منخفض"

    def test_missing_field_does_not_fire(self) -> None:
        """A rule whose field is absent does not fire, and does not crash."""
        item = {"amount": "10"}
        report = score("INV-4", item, self._rules())
        assert report.score == Decimal("0")

    def test_unknown_operator_is_refused(self) -> None:
        """An operator the engine does not know is refused at load."""
        with pytest.raises(ValueError, match="known op"):
            load_risk_rules([{"rule_id": "x", "field": "amount", "op": "between", "value": "1"}])


class TestInvoiceLineRates:
    """F-04: each line is taxed at its own rate, and rounding is the project's."""

    def test_an_export_line_at_zero_is_not_taxed(self) -> None:
        """A 1,000 line at 0% beside a 500 line at 14% is 70 of tax, not 210.

        One rate for the whole invoice charged the export line at the standard
        rate and then reported the difference as a total mismatch the filer
        never made.
        """
        invoice = _invoice()
        invoice["lines"] = [{"net": "1000.00", "rate": "0.00"}, {"net": "500.00"}]
        invoice["total"] = "1570.00"
        report = validate_invoice(invoice, vat_rate="0.14")
        assert report.is_valid
        assert report.vat == Decimal("70.00")
        assert report.to_dict()["vat_by_rate"] == {"0.00": "0.00", "0.14": "70.00"}

    def test_a_line_rate_outside_zero_to_one_is_reported(self) -> None:
        """A line stating 14 instead of 0.14 is reported, not multiplied by."""
        invoice = _invoice()
        invoice["lines"] = [{"net": "1000.00", "rate": "14"}]
        invoice["total"] = "1140.00"
        report = validate_invoice(invoice, vat_rate="0.14")
        assert any(issue.code == "bad_rate" for issue in report.issues)

    def test_line_rounding_follows_the_project_law(self) -> None:
        """1.00 at 12.5% is 0.13 half up and 0.12 under banker's rounding."""
        invoice = _invoice()
        invoice["lines"] = [{"net": "1.00", "rate": "0.125"}]
        invoice["total"] = "1.13"
        half_up = validate_invoice(invoice, vat_rate="0.14")
        assert half_up.vat == Decimal("0.13")
        even = validate_invoice(invoice, vat_rate="0.14", settings=MoneySettings(law="half_even"))
        assert even.vat == Decimal("0.12")
