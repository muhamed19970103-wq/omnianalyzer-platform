"""P1-36, the trial balance and the general ledger held against each other.

The pack already read a trial balance and summarised a ledger. What it could not
do is answer the question an accountant asks before signing anything: does the
trial balance in front of me come from this ledger? Two accounts with the same
code were added together without a word, and there was no tie-out at all.

These tests pin both: a code counted twice is named, and the tie-out reports the
accounts that disagree, the accounts only one side carries, and the exact
difference, with no tolerance and no rounding.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from omni.fiscal.ledger import (
    GlLine,
    TrialBalance,
    build_trial_balance,
    reconcile_to_gl,
)

DAY = date(2026, 3, 31)


def line(account: str, *, debit: str = "0", credit: str = "0", day: date = DAY) -> GlLine:
    """One posted ledger line."""
    return GlLine(entry_date=day, account=account, debit=Decimal(debit), credit=Decimal(credit))


def balanced_lines() -> list[GlLine]:
    """A small ledger that balances: cash in, revenue out, a sale on credit."""
    return [
        line("1101", debit="10000.00"),
        line("4101", credit="10000.00"),
        line("1101", debit="5750.00"),
        line("4101", credit="5000.00"),
        line("2101", credit="750.00"),
    ]


def balanced_trial_balance() -> TrialBalance:
    """The trial balance the same ledger produces."""
    return build_trial_balance(
        [
            {"account_code": "1101", "account_name": "النقدية", "debit": "15750.00", "credit": "0"},
            {
                "account_code": "2101",
                "account_name": "ض.ق.م مستحقة",
                "debit": "0",
                "credit": "750.00",
            },
            {
                "account_code": "4101",
                "account_name": "الإيرادات",
                "debit": "0",
                "credit": "15000.00",
            },
        ]
    )


class TestDuplicateCodes:
    """A code on two rows is a total that is wrong by the second row."""

    def test_a_code_counted_twice_is_named(self) -> None:
        """The trial balance says which codes appear more than once."""
        trial_balance = build_trial_balance(
            [
                {"account_code": "1101", "account_name": "النقدية", "debit": "100", "credit": "0"},
                {"account_code": "1101", "account_name": "النقدية", "debit": "200", "credit": "0"},
                {
                    "account_code": "4101",
                    "account_name": "الإيرادات",
                    "debit": "0",
                    "credit": "300",
                },
            ]
        )
        assert trial_balance.duplicate_codes == ("1101",)
        assert trial_balance.to_dict()["duplicate_codes"] == ["1101"]

    def test_a_clean_trial_balance_names_none(self) -> None:
        """Nothing is reported when every account appears once."""
        assert balanced_trial_balance().duplicate_codes == ()

    def test_the_tie_out_refuses_a_code_it_would_have_to_choose_between(self) -> None:
        """Two rows for one account is a question, and the tie-out does not answer it by picking."""
        doubled = build_trial_balance(
            [
                {"account_code": "1101", "account_name": "النقدية", "debit": "100", "credit": "0"},
                {"account_code": "1101", "account_name": "النقدية", "debit": "200", "credit": "0"},
            ]
        )
        with pytest.raises(ValueError, match="appears on two trial balance rows"):
            reconcile_to_gl(doubled, [line("1101", debit="300")])


class TestTheTieOut:
    """The trial balance against the ledger, account by account."""

    def test_a_trial_balance_produced_from_the_ledger_agrees(self) -> None:
        """Same accounts, same balances, no difference."""
        tie_out = reconcile_to_gl(balanced_trial_balance(), balanced_lines())
        assert tie_out.agrees is True
        assert tie_out.difference == Decimal("0")
        assert tie_out.disagreeing == ()
        assert [row.account for row in tie_out.rows] == ["1101", "2101", "4101"]
        assert tie_out.to_dict()["agrees"] is True

    def test_an_account_that_disagrees_is_named_with_the_exact_difference(self) -> None:
        """The number is exact: a reader signing the tie-out is checking the same figure."""
        lines = balanced_lines()
        lines[0] = line("1101", debit="10000.01")
        tie_out = reconcile_to_gl(balanced_trial_balance(), lines)
        assert tie_out.agrees is False
        assert [row.account for row in tie_out.disagreeing] == ["1101"]
        assert tie_out.disagreeing[0].difference == Decimal("-0.01")
        assert tie_out.to_dict()["disagreeing"] == ["1101"]

    def test_an_account_only_the_ledger_has_is_named(self) -> None:
        """A posting the trial balance never carried is a disagreement on its own."""
        lines = balanced_lines()
        lines.append(line("5101", debit="0"))
        tie_out = reconcile_to_gl(balanced_trial_balance(), lines)
        assert tie_out.only_in_ledger == ("5101",)
        assert tie_out.agrees is False

    def test_an_account_only_the_trial_balance_has_is_named(self) -> None:
        """An account the ledger never posted cannot be tied to anything."""
        trial_balance = build_trial_balance(
            [
                {"account_code": "1101", "account_name": "النقدية", "debit": "15750.00"},
                {"account_code": "2101", "account_name": "ض.ق.م مستحقة", "credit": "750.00"},
                {"account_code": "4101", "account_name": "الإيرادات", "credit": "15000.00"},
                {"account_code": "9999", "account_name": "حساب مقفل", "debit": "0"},
            ]
        )
        tie_out = reconcile_to_gl(trial_balance, balanced_lines())
        assert tie_out.only_in_trial_balance == ("9999",)
        assert tie_out.agrees is False

    def test_a_row_without_a_code_cannot_be_tied(self) -> None:
        """A tie-out matches on the account code; a name alone is not a key."""
        trial_balance = build_trial_balance([{"account_name": "النقدية", "debit": "100"}])
        with pytest.raises(ValueError, match="has no account code to tie on"):
            reconcile_to_gl(trial_balance, [line("1101", debit="100")])

    def test_an_empty_ledger_is_refused(self) -> None:
        """Nothing to tie to is an error, not a clean result."""
        with pytest.raises(ValueError, match="no ledger lines"):
            reconcile_to_gl(balanced_trial_balance(), [])

    def test_a_negative_amount_is_refused_on_the_ledger_side_too(self) -> None:
        """A posted line carries a side; a negative amount is a sign the side was not used."""
        with pytest.raises(ValueError, match="negative amount"):
            reconcile_to_gl(balanced_trial_balance(), [line("1101", debit="-1")])
