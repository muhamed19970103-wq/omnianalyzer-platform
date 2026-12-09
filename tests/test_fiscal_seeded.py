"""Seeded-discrepancy detection: plant known errors and check each is found.

The corpus below is declared generated. Every planted error is written with its
expected number, and the test asserts the detector reports exactly that number,
in the right place, and reports nothing where nothing was planted.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from omni.fiscal.bank import BookLine, parse_statement_rows, reconcile
from omni.fiscal.classify import UNCLASSIFIED, classify, load_rules
from omni.fiscal.ledger import build_trial_balance
from omni.fiscal.recompute import REAL_DIFFERENCE, ROUNDING_ONLY, recompute_tax
from omni.fiscal.risk import load_rules as load_risk_rules
from omni.fiscal.risk import score
from omni.fiscal.vat import VatDoc, reconcile_three_way

# Planted facts, declared here so the assertions cannot drift from the corpus.
PLANTED_TB_GAP = "0.01"
PLANTED_BANK_FEE = "150.00"
PLANTED_UNCLEARED_CHEQUE = "500.00"
PLANTED_VAT_SHORTFALL = "50.00"
PLANTED_ROUNDING_CASE = ("123.45", "0.14", "17.283")
PLANTED_REAL_CASE = ("1000.00", "0.14", "130.00")


def _tb_rows() -> list[dict[str, str]]:
    """A trial balance with one planted 0.01 imbalance on the admin expense line."""
    return [
        {"account_code": "1000", "account_name": "الصندوق", "debit": "250000.00", "credit": "0"},
        {"account_code": "1100", "account_name": "العملاء", "debit": "480000.00", "credit": "0"},
        {"account_code": "2000", "account_name": "الموردون", "debit": "0", "credit": "310000.00"},
        {"account_code": "3000", "account_name": "رأس المال", "debit": "0", "credit": "300000.00"},
        {
            "account_code": "4000",
            "account_name": "إيرادات النشاط",
            "debit": "0",
            "credit": "900000.00",
        },
        {
            "account_code": "5000",
            "account_name": "تكلفة النشاط",
            "debit": "620000.00",
            "credit": "0",
        },
        {
            "account_code": "6000",
            "account_name": "مصروفات إدارية",
            "debit": "160000.01",
            "credit": "0",
        },
    ]


def _statement() -> list[dict[str, str]]:
    return [
        {"date": "01/01/2026", "amount": "50000.00", "description": "رصيد افتتاحي"},
        {
            "date": "05/01/2026",
            "reference": "TRF-1",
            "credit": "12000.00",
            "debit": "",
            "description": "تحصيل",
        },
        {
            "date": "07/01/2026",
            "reference": "CHQ-9",
            "debit": "3000.00",
            "credit": "",
            "description": "شيك",
        },
        {
            "date": "20/01/2026",
            "reference": "FEE-1",
            "debit": "150.00",
            "credit": "",
            "description": "مصاريف بنكية",
        },
        {"date": "31/01/2026", "amount": "58850.00", "description": "رصيد ختامي"},
    ]


class TestSeededDiscrepancies:
    """Every planted error is found once, with its number."""

    def test_trial_balance_gap_is_found_exactly(self) -> None:
        """The planted 0.01 shows as a 0.01 difference, not as balanced."""
        tb = build_trial_balance(_tb_rows())
        assert tb.difference == Decimal(PLANTED_TB_GAP)
        assert not tb.is_balanced

    def test_bank_fee_is_the_only_statement_only_line(self) -> None:
        """The bank fee is the one line the books do not have."""
        movements, balances = parse_statement_rows(_statement())
        book = [
            BookLine(date(2026, 1, 5), "TRF-1", debit=Decimal("12000.00"), credit=Decimal("0")),
            BookLine(date(2026, 1, 7), "CHQ-9", debit=Decimal("0"), credit=Decimal("3000.00")),
            BookLine(date(2026, 1, 30), "CHQ-10", debit=Decimal("0"), credit=Decimal("500.00")),
        ]
        result = reconcile(movements, book, book_balance="58500.00", balances=balances)
        assert [line.reference for line in result.statement_only] == ["FEE-1"]
        assert result.statement_only[0].debit == Decimal(PLANTED_BANK_FEE)
        assert [line.reference for line in result.book_only] == ["CHQ-10"]
        assert result.book_only[0].credit == Decimal(PLANTED_UNCLEARED_CHEQUE)
        assert result.difference == Decimal("0.00")

    def test_bank_reconciliation_breaks_when_a_planted_line_is_removed(self) -> None:
        """Dropping the fee from the statement leaves a 150.00 unreconciled gap."""
        movements, balances = parse_statement_rows(_statement())
        without_fee = [line for line in movements if line.reference != "FEE-1"]
        book = [
            BookLine(date(2026, 1, 5), "TRF-1", debit=Decimal("12000.00"), credit=Decimal("0")),
            BookLine(date(2026, 1, 7), "CHQ-9", debit=Decimal("0"), credit=Decimal("3000.00")),
        ]
        result = reconcile(without_fee, book, book_balance="59000.00", balances=balances)
        assert result.difference == Decimal(PLANTED_BANK_FEE)
        assert not result.is_reconciled

    def test_vat_shortfall_is_found_in_its_own_period(self) -> None:
        """Three clean months and one short by 50 gives exactly two mismatches."""
        ledger = [
            VatDoc("2026-01", Decimal("100000"), Decimal("14000.00")),
            VatDoc("2026-02", Decimal("100000"), Decimal("14000.00")),
            VatDoc("2026-03", Decimal("100000"), Decimal("14000.00")),
        ]
        filed = [
            VatDoc("2026-01", Decimal("100000"), Decimal("14000.00")),
            VatDoc("2026-02", Decimal("100000"), Decimal("14000.00")),
            VatDoc("2026-03", Decimal("100000"), Decimal("13950.00")),
        ]
        report = reconcile_three_way(ledger, filed, ledger)
        assert report.to_dict()["mismatch_count"] == 2
        assert {item.period for item in report.mismatches} == {"2026-03"}
        assert report.mismatches[0].difference == Decimal(PLANTED_VAT_SHORTFALL)
        clean = [item.period for item in report.periods if item.agrees]
        assert clean == ["2026-01", "2026-02"]

    def test_rounding_is_not_reported_as_a_real_difference(self) -> None:
        """The planted 17.283 case is classified as rounding, not as an error."""
        net, rate, recorded = PLANTED_ROUNDING_CASE
        result = recompute_tax(net, rate, recorded)
        assert result.verdict == ROUNDING_ONLY
        assert result.real_part == Decimal("0.003")

    def test_real_difference_is_not_absorbed_into_rounding(self) -> None:
        """A 10.00 shortfall is a real difference even though rounding also ran."""
        net, rate, recorded = PLANTED_REAL_CASE
        result = recompute_tax(net, rate, recorded)
        assert result.verdict == REAL_DIFFERENCE
        assert result.real_part == Decimal("-10.00")
        assert result.rounding_part == Decimal("0.00")

    def test_one_unclassified_line_out_of_ten(self) -> None:
        """Nine lines match a rule and the planted tenth stays unclassified."""
        rules = load_rules([{"rule_id": "rent", "category": "إيجار", "keywords": ["إيجار"]}])
        lines = [
            {"description": "إيجار شهر", "amount": "1000", "account": "6100"} for _ in range(9)
        ]
        lines.append({"description": "بند بلا قاعدة", "amount": "999", "account": "9999"})
        report = classify(lines, rules)
        assert report["unclassified"] == 1
        assert report["lines"][-1]["category"] == UNCLASSIFIED

    def test_one_high_risk_invoice_out_of_three(self) -> None:
        """Only the invoice with the large amount and late payment scores high."""
        rules = load_risk_rules(
            [
                {"rule_id": "big", "field": "amount", "op": "gt", "value": "10000", "weight": "6"},
                {
                    "rule_id": "late",
                    "field": "days_overdue",
                    "op": "gt",
                    "value": "30",
                    "weight": "5",
                },
            ]
        )
        items = {
            "INV-1": {"amount": "20000", "days_overdue": "45"},
            "INV-2": {"amount": "5000", "days_overdue": "10"},
            "INV-3": {"amount": "9000", "days_overdue": "5"},
        }
        reports = {key: score(key, value, rules) for key, value in items.items()}
        assert reports["INV-1"].score == Decimal("11")
        assert reports["INV-1"].band == "مرتفع"
        assert reports["INV-2"].score == Decimal("0")
        assert reports["INV-3"].score == Decimal("0")
