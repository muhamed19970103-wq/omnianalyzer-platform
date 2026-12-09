"""Known-answer tests for money rounding and the trial balance."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from omni.fiscal.ledger import GlLine, analyse_gl, build_trial_balance
from omni.fiscal.money import LAWS, MoneyError, as_decimal, money, round_by_law, sum_money


class TestAsDecimal:
    """Reading an amount is exact or refused."""

    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("1,234.56", Decimal("1234.56")),
            ("-12.5", Decimal("-12.5")),
            (7, Decimal("7")),
            (Decimal("0.10"), Decimal("0.10")),
        ],
    )
    def test_reads_exact_values(self, raw: object, expected: Decimal) -> None:
        """Strings, ints and Decimals read exactly."""
        assert as_decimal(raw) == expected

    def test_refuses_float(self) -> None:
        """A float is refused because it is not exact."""
        with pytest.raises(MoneyError, match="float"):
            as_decimal(0.1)

    def test_refuses_boolean(self) -> None:
        """True is not one pound."""
        with pytest.raises(MoneyError, match="boolean"):
            as_decimal(True)

    def test_refuses_garbage(self) -> None:
        """Text that is not a number is refused with its value."""
        with pytest.raises(MoneyError, match="not a number"):
            as_decimal("12.3.4")


class TestRoundingLaws:
    """Each law has one known answer at the half point."""

    def test_half_up_rounds_the_half_away(self) -> None:
        """0.125 to two places under half_up is 0.13."""
        assert round_by_law(Decimal("0.125"), "half_up") == Decimal("0.13")

    def test_half_even_goes_to_the_even_digit(self) -> None:
        """0.125 to two places under half_even is 0.12, and 0.135 is 0.14."""
        assert round_by_law(Decimal("0.125"), "half_even") == Decimal("0.12")
        assert round_by_law(Decimal("0.135"), "half_even") == Decimal("0.14")

    def test_down_truncates(self) -> None:
        """0.129 to two places under down is 0.12."""
        assert round_by_law(Decimal("0.129"), "down") == Decimal("0.12")

    def test_laws_disagree_at_the_half_point(self) -> None:
        """The three laws do not agree on 0.125, which is why the law is declared."""
        answers = {name: round_by_law(Decimal("0.125"), name) for name in LAWS}
        assert answers == {
            "half_up": Decimal("0.13"),
            "half_even": Decimal("0.12"),
            "down": Decimal("0.12"),
        }

    def test_unknown_law_is_refused(self) -> None:
        """An unknown law name is refused, not replaced by a default."""
        with pytest.raises(MoneyError, match="unknown rounding law"):
            round_by_law(Decimal("1"), "round_somehow")

    def test_zero_places(self) -> None:
        """Rounding to whole pounds keeps the law: 2.5 becomes 3 under half_up."""
        assert round_by_law(Decimal("2.5"), "half_up", places=0) == Decimal("3")
        assert round_by_law(Decimal("2.5"), "half_even", places=0) == Decimal("2")

    def test_money_rounds_after_reading(self) -> None:
        """money() reads then rounds, so a stored string keeps its exact value."""
        assert money("100.005") == Decimal("100.01")

    def test_sum_money_is_exact(self) -> None:
        """0.10 + 0.20 is exactly 0.30, which a float sum would not give."""
        assert sum_money(["0.10", "0.20"]) == Decimal("0.30")


def _tb_rows() -> list[dict[str, str]]:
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
            "debit": "160000.00",
            "credit": "0",
        },
    ]


class TestTrialBalance:
    """A balanced trial balance balances, and an unbalanced one says by how much."""

    def test_known_totals(self) -> None:
        """The fixture totals are 1,510,000 on each side and the difference is zero."""
        tb = build_trial_balance(_tb_rows())
        assert tb.total_debit == Decimal("1510000.00")
        assert tb.total_credit == Decimal("1510000.00")
        assert tb.difference == Decimal("0.00")
        assert tb.is_balanced

    def test_net_and_side(self) -> None:
        """Revenue nets to a credit balance of 900,000."""
        tb = build_trial_balance(_tb_rows())
        revenue = next(row for row in tb.accounts if row.code == "4000")
        assert revenue.net == Decimal("-900000.00")
        assert revenue.side == "credit"

    def test_unbalanced_reports_exact_difference(self) -> None:
        """A one-piastre error is reported as 0.01, not rounded away."""
        rows = _tb_rows()
        rows[6]["debit"] = "160000.01"
        tb = build_trial_balance(rows)
        assert tb.difference == Decimal("0.01")
        assert not tb.is_balanced
        assert tb.to_dict()["difference"] == "0.01"

    def test_row_on_both_sides_is_kept_and_named(self) -> None:
        """A row with debit and credit both set is kept and listed, not netted."""
        rows = [{"account_code": "1300", "account_name": "مخزون", "debit": "500", "credit": "200"}]
        tb = build_trial_balance(rows)
        assert tb.accounts[0].net == Decimal("300")
        assert tb.both_sides == ("1300",)

    def test_row_without_identity_is_refused(self) -> None:
        """A row with no code and no name cannot be placed."""
        with pytest.raises(ValueError, match="neither an account code nor a name"):
            build_trial_balance([{"debit": "10"}])

    def test_arabic_headers_are_read(self) -> None:
        """Arabic column names work the same way as English ones."""
        tb = build_trial_balance(
            [{"كود_الحساب": "1000", "اسم_الحساب": "الصندوق", "مدين": "50", "دائن": "0"}]
        )
        assert tb.total_debit == Decimal("50")


class TestGlAnalysis:
    """The ledger summary counts lines, dates and sides."""

    def _lines(self) -> list[GlLine]:
        return [
            GlLine(date(2025, 1, 5), "1100", debit=Decimal("1000.00")),
            GlLine(date(2025, 2, 20), "1100", debit=Decimal("500.00")),
            GlLine(date(2025, 3, 1), "1100", credit=Decimal("300.00")),
            GlLine(date(2025, 1, 5), "4000", credit=Decimal("1000.00")),
            GlLine(date(2025, 2, 20), "4000", credit=Decimal("500.00")),
            GlLine(date(2025, 3, 1), "4000", debit=Decimal("300.00")),
        ]

    def test_known_answer(self) -> None:
        """Two accounts, six lines, 1,800 on each side, balanced."""
        report = analyse_gl(self._lines())
        assert report["account_count"] == 2
        assert report["line_count"] == 6
        assert report["total_debit"] == "1800.00"
        assert report["total_credit"] == "1800.00"
        assert report["difference"] == "0.00"
        assert report["is_balanced"] is True

    def test_account_dates_and_net(self) -> None:
        """Account 1100 runs 2025-01-05 to 2025-03-01 and nets 1,200 debit."""
        report = analyse_gl(self._lines())
        row = next(item for item in report["accounts"] if item["account"] == "1100")
        assert row["lines"] == 3
        assert row["net"] == "1200.00"
        assert row["first_date"] == "2025-01-05"
        assert row["last_date"] == "2025-03-01"

    def test_negative_amount_is_refused(self) -> None:
        """A negative amount is refused; the side carries the sign."""
        with pytest.raises(ValueError, match="negative amount"):
            analyse_gl([GlLine(date(2025, 1, 1), "1100", debit=Decimal("-1"))])

    def test_empty_ledger_is_refused(self) -> None:
        """An empty ledger has no answer to give."""
        with pytest.raises(ValueError, match="no ledger lines"):
            analyse_gl([])
