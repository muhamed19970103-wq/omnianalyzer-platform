"""Trial balance and general ledger analysis.

The trial balance is read as account rows with a debit column and a credit
column. Nothing is inferred: an account whose debit and credit are both
non-zero is kept that way and reported, not netted silently, and the balance
check reports the exact difference rather than a rounded one.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any

from omni.fiscal.money import ZERO, as_decimal

__all__ = [
    "AccountBalance",
    "GlLine",
    "GlSummary",
    "TrialBalance",
    "analyse_gl",
    "build_trial_balance",
]


@dataclass(frozen=True)
class AccountBalance:
    """One account's totals as they appear in the trial balance."""

    code: str
    name: str
    debit: Decimal
    credit: Decimal

    @property
    def net(self) -> Decimal:
        """Debit minus credit; positive means a debit balance."""
        return self.debit - self.credit

    @property
    def side(self) -> str:
        """``debit``, ``credit`` or ``zero`` for this account's net balance."""
        net = self.net
        if net > 0:
            return "debit"
        if net < 0:
            return "credit"
        return "zero"


@dataclass(frozen=True)
class TrialBalance:
    """A whole trial balance, with its balance check kept explicit."""

    accounts: tuple[AccountBalance, ...]
    both_sides: tuple[str, ...] = ()

    @property
    def total_debit(self) -> Decimal:
        """Sum of every debit column."""
        return sum((row.debit for row in self.accounts), ZERO)

    @property
    def total_credit(self) -> Decimal:
        """Sum of every credit column."""
        return sum((row.credit for row in self.accounts), ZERO)

    @property
    def difference(self) -> Decimal:
        """Debit total minus credit total; zero when the balance balances."""
        return self.total_debit - self.total_credit

    @property
    def is_balanced(self) -> bool:
        """True only when the difference is exactly zero."""
        return self.difference == ZERO

    def to_dict(self) -> dict[str, Any]:
        """Canonical, JSON-safe form with every amount as a string."""
        return {
            "accounts": [
                {
                    "code": row.code,
                    "name": row.name,
                    "debit": str(row.debit),
                    "credit": str(row.credit),
                    "net": str(row.net),
                    "side": row.side,
                }
                for row in self.accounts
            ],
            "count": len(self.accounts),
            "total_debit": str(self.total_debit),
            "total_credit": str(self.total_credit),
            "difference": str(self.difference),
            "is_balanced": self.is_balanced,
            "accounts_on_both_sides": list(self.both_sides),
        }


def _text(row: Mapping[str, Any], *names: str) -> str:
    for name in names:
        if name in row and row[name] is not None:
            return str(row[name]).strip()
    return ""


def _amount(row: Mapping[str, Any], *names: str, field_name: str) -> Decimal:
    for name in names:
        if name in row and row[name] not in (None, ""):
            return as_decimal(row[name], field=field_name)
    return ZERO


def build_trial_balance(rows: Iterable[Mapping[str, Any]]) -> TrialBalance:
    """Build a trial balance from rows with account, debit and credit columns.

    Column names are matched in Arabic and English. A row with both columns
    non-zero is kept and its account code is listed in ``both_sides`` so the
    reader sees it instead of a netted number.
    """
    accounts: list[AccountBalance] = []
    both: list[str] = []
    for index, row in enumerate(rows):
        code = _text(row, "account_code", "code", "رقم_الحساب", "كود_الحساب")
        name = _text(row, "account_name", "name", "اسم_الحساب")
        if not code and not name:
            raise ValueError(f"row {index} has neither an account code nor a name")
        debit = _amount(row, "debit", "مدين", field_name=f"debit[{index}]")
        credit = _amount(row, "credit", "دائن", field_name=f"credit[{index}]")
        if ZERO not in (debit, credit):
            both.append(code or name)
        accounts.append(AccountBalance(code=code, name=name, debit=debit, credit=credit))
    return TrialBalance(accounts=tuple(accounts), both_sides=tuple(both))


@dataclass(frozen=True)
class GlLine:
    """One posted ledger line."""

    entry_date: date
    account: str
    debit: Decimal = ZERO
    credit: Decimal = ZERO
    reference: str = ""


@dataclass(frozen=True)
class GlSummary:
    """What the ledger says about one account."""

    account: str
    lines: int
    debit: Decimal
    credit: Decimal
    first_date: date
    last_date: date

    @property
    def net(self) -> Decimal:
        """Debit minus credit over every line."""
        return self.debit - self.credit

    def to_dict(self) -> dict[str, Any]:
        """Canonical, JSON-safe form."""
        return {
            "account": self.account,
            "lines": self.lines,
            "debit": str(self.debit),
            "credit": str(self.credit),
            "net": str(self.net),
            "first_date": self.first_date.isoformat(),
            "last_date": self.last_date.isoformat(),
        }


def analyse_gl(lines: Sequence[GlLine]) -> dict[str, Any]:
    """Summarise a ledger per account and check that it balances.

    Returns per-account totals with line counts and date ranges, the ledger
    total debit and credit, and the exact difference.
    """
    if not lines:
        raise ValueError("no ledger lines to analyse")
    per: dict[str, dict[str, Any]] = {}
    for line in lines:
        if min(line.debit, line.credit) < ZERO:
            raise ValueError("a ledger line has a negative amount; pass the side instead")
        bucket = per.setdefault(
            line.account,
            {
                "lines": 0,
                "debit": ZERO,
                "credit": ZERO,
                "first": line.entry_date,
                "last": line.entry_date,
            },
        )
        bucket["lines"] += 1
        bucket["debit"] += line.debit
        bucket["credit"] += line.credit
        bucket["first"] = min(bucket["first"], line.entry_date)
        bucket["last"] = max(bucket["last"], line.entry_date)
    summaries = [
        GlSummary(
            account=account,
            lines=bucket["lines"],
            debit=bucket["debit"],
            credit=bucket["credit"],
            first_date=bucket["first"],
            last_date=bucket["last"],
        )
        for account, bucket in sorted(per.items())
    ]
    total_debit = sum((row.debit for row in summaries), ZERO)
    total_credit = sum((row.credit for row in summaries), ZERO)
    return {
        "accounts": [row.to_dict() for row in summaries],
        "account_count": len(summaries),
        "line_count": len(lines),
        "total_debit": str(total_debit),
        "total_credit": str(total_credit),
        "difference": str(total_debit - total_credit),
        "is_balanced": total_debit == total_credit,
    }
