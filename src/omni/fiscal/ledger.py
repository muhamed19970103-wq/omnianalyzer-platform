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
    "AccountTieOut",
    "GlLine",
    "GlSummary",
    "TieOut",
    "TrialBalance",
    "analyse_gl",
    "build_trial_balance",
    "reconcile_to_gl",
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
    #: Account codes that appear on more than one row. A code counted twice is a
    #: total that is wrong by the second row, so the codes are named, not merged:
    #: merging two rows would hide a source that posted the account twice.
    duplicate_codes: tuple[str, ...] = ()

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
            "duplicate_codes": list(self.duplicate_codes),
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
    seen: dict[str, int] = {}
    for index, row in enumerate(rows):
        code = _text(row, "account_code", "code", "رقم_الحساب", "كود_الحساب")
        name = _text(row, "account_name", "name", "اسم_الحساب")
        if not code and not name:
            raise ValueError(f"row {index} has neither an account code nor a name")
        debit = _amount(row, "debit", "مدين", field_name=f"debit[{index}]")
        credit = _amount(row, "credit", "دائن", field_name=f"credit[{index}]")
        if ZERO not in (debit, credit):
            both.append(code or name)
        if code:
            seen[code] = seen.get(code, 0) + 1
        accounts.append(AccountBalance(code=code, name=name, debit=debit, credit=credit))
    duplicates = tuple(sorted(code for code, count in seen.items() if count > 1))
    return TrialBalance(
        accounts=tuple(accounts), both_sides=tuple(both), duplicate_codes=duplicates
    )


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
        _refuse_negative(line)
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


def _refuse_negative(line: GlLine) -> None:
    """A posted line carries a side, never a negative amount on the wrong side."""
    if min(line.debit, line.credit) < ZERO:
        raise ValueError("a ledger line has a negative amount; pass the side instead")


def _posted_totals(lines: Iterable[GlLine]) -> dict[str, tuple[Decimal, Decimal]]:
    """Debit and credit totals per account, exactly as the ledger posts them."""
    posted: dict[str, tuple[Decimal, Decimal]] = {}
    for line in lines:
        _refuse_negative(line)
        debit, credit = posted.get(line.account, (ZERO, ZERO))
        posted[line.account] = (debit + line.debit, credit + line.credit)
    return posted


@dataclass(frozen=True)
class AccountTieOut:
    """One account as the trial balance states it and as the ledger posts it."""

    account: str
    tb_debit: Decimal
    tb_credit: Decimal
    gl_debit: Decimal
    gl_credit: Decimal

    @property
    def tb_net(self) -> Decimal:
        """The balance the trial balance states."""
        return self.tb_debit - self.tb_credit

    @property
    def gl_net(self) -> Decimal:
        """The balance the ledger posts."""
        return self.gl_debit - self.gl_credit

    @property
    def difference(self) -> Decimal:
        """Trial balance balance minus ledger balance; zero when they agree."""
        return self.tb_net - self.gl_net

    @property
    def agrees(self) -> bool:
        """True only when the two sides come to exactly the same balance."""
        return self.difference == ZERO

    def to_dict(self) -> dict[str, Any]:
        """Canonical, JSON-safe form with every amount as a string."""
        return {
            "account": self.account,
            "tb_debit": str(self.tb_debit),
            "tb_credit": str(self.tb_credit),
            "tb_net": str(self.tb_net),
            "gl_debit": str(self.gl_debit),
            "gl_credit": str(self.gl_credit),
            "gl_net": str(self.gl_net),
            "difference": str(self.difference),
            "agrees": self.agrees,
        }


@dataclass(frozen=True)
class TieOut:
    """A trial balance held against the ledger it was supposed to come from.

    The accounts are named in three groups rather than one number: the ones both
    sides carry, the ones only the trial balance has, and the ones only the
    ledger has. An account that is missing from one side is a disagreement even
    when every account present agrees, so it cannot be folded into a zero.
    """

    rows: tuple[AccountTieOut, ...] = ()
    only_in_trial_balance: tuple[str, ...] = ()
    only_in_ledger: tuple[str, ...] = ()

    @property
    def disagreeing(self) -> tuple[AccountTieOut, ...]:
        """The accounts both sides carry, with a difference between them."""
        return tuple(row for row in self.rows if not row.agrees)

    @property
    def difference(self) -> Decimal:
        """The sum of the per-account differences, exactly."""
        return sum((row.difference for row in self.rows), ZERO)

    @property
    def agrees(self) -> bool:
        """True only when every account agrees and neither side carries an extra one."""
        return not self.only_in_trial_balance and not self.only_in_ledger and not self.disagreeing

    def to_dict(self) -> dict[str, Any]:
        """Canonical, JSON-safe form: the rows, the orphans and the verdict."""
        return {
            "rows": [row.to_dict() for row in self.rows],
            "account_count": len(self.rows),
            "disagreeing": [row.account for row in self.disagreeing],
            "only_in_trial_balance": list(self.only_in_trial_balance),
            "only_in_ledger": list(self.only_in_ledger),
            "difference": str(self.difference),
            "agrees": self.agrees,
        }


def reconcile_to_gl(trial_balance: TrialBalance, lines: Sequence[GlLine]) -> TieOut:
    """Tie a trial balance to the ledger it should have been produced from.

    Every account is matched by code, and the two sides are compared on the net
    balance with no rounding and no tolerance: an accountant signing the tie-out
    is answering whether the two reports are the same report.

    Raises:
        ValueError: the ledger is empty, a trial balance row has no account code
            to tie on, or one code appears on two trial balance rows. Each of
            those is a question the tie-out cannot answer by choosing a row.
    """
    if not lines:
        raise ValueError("no ledger lines to tie the trial balance to")
    posted = _posted_totals(lines)
    stated: dict[str, AccountBalance] = {}
    for row in trial_balance.accounts:
        if not row.code:
            raise ValueError(f"trial balance row {row.name!r} has no account code to tie on")
        if row.code in stated:
            raise ValueError(
                f"account {row.code!r} appears on two trial balance rows; tie each account once"
            )
        stated[row.code] = row
    rows = [
        AccountTieOut(
            account=account,
            tb_debit=stated[account].debit,
            tb_credit=stated[account].credit,
            gl_debit=posted[account][0],
            gl_credit=posted[account][1],
        )
        for account in sorted(set(stated) & set(posted))
    ]
    return TieOut(
        rows=tuple(rows),
        only_in_trial_balance=tuple(sorted(set(stated) - set(posted))),
        only_in_ledger=tuple(sorted(set(posted) - set(stated))),
    )
