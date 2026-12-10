"""One shape for every bank statement, whatever the file format.

A reconciliation needs the same six facts from every bank: the date, what the
line says, how much left the account, how much came in, the balance after it,
and the bank's own reference. OFX, MT940 and CAMT.053 all carry those facts in
different clothes, so each reader fills this one record and nothing downstream
needs to know which file it came from.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date as _date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

from omni.core.exceptions import OmniError

MONEY_QUANT = Decimal("0.01")


class StatementError(OmniError):
    """A statement that cannot be read as the format it claims to be.

    The code says which kind of failure it was, so a caller can tell "not a
    statement at all" from "a statement with one broken line", and the context
    carries the line or entry that broke.
    """

    def __init__(
        self,
        message: str,
        *,
        code: str = "OMNI-BNK-002",
        context: dict[str, Any] | None = None,
    ) -> None:
        """Build the error with its taxonomy code and structured context."""
        super().__init__(message, code=code, context=context or {})


def money(value: str | Decimal, *, what: str = "amount") -> Decimal:
    """A Decimal rounded to the currency's minor unit, never a float.

    The rounding mode is explicit (half up) because a bank statement's last
    piastre has to land the same way twice; floats are refused outright.
    """
    if isinstance(value, float):
        raise StatementError(
            f"{what} arrived as a float; money is read as text and kept as Decimal",
            code="OMNI-BNK-004",
            context={"what": what},
        )
    try:
        amount = value if isinstance(value, Decimal) else Decimal(value.strip())
    except (InvalidOperation, AttributeError) as exc:
        raise StatementError(
            f"{what} is not a number: {value!r}",
            code="OMNI-BNK-004",
            context={"what": what, "value": str(value)[:80]},
        ) from exc
    return amount.quantize(MONEY_QUANT, rounding=ROUND_HALF_UP)


@dataclass(frozen=True, slots=True)
class BankTransaction:
    """One movement on the statement, in the shape every reader produces."""

    date: _date | None
    description: str
    debit: Decimal | None = None
    credit: Decimal | None = None
    balance: Decimal | None = None
    reference: str = ""
    currency: str = ""
    source_format: str = ""

    @property
    def signed_amount(self) -> Decimal | None:
        """The movement as one signed number: credit positive, debit negative."""
        if self.credit is not None:
            return self.credit
        if self.debit is not None:
            return -self.debit
        return None

    def to_dict(self) -> dict[str, Any]:
        """Serialise for the report; Decimals become strings, never floats."""
        return {
            "date": self.date.isoformat() if self.date else None,
            "description": self.description,
            "debit": str(self.debit) if self.debit is not None else None,
            "credit": str(self.credit) if self.credit is not None else None,
            "balance": str(self.balance) if self.balance is not None else None,
            "reference": self.reference,
            "currency": self.currency,
            "source_format": self.source_format,
        }


@dataclass(slots=True)
class StatementRead:
    """A whole statement: its movements, its balances, and what was assumed."""

    source_format: str
    currency: str = ""
    account: str = ""
    opening_balance: Decimal | None = None
    closing_balance: Decimal | None = None
    transactions: tuple[BankTransaction, ...] = ()
    notes: tuple[str, ...] = field(default_factory=tuple)

    def to_dict(self) -> dict[str, Any]:
        """Serialise for the report."""
        return {
            "source_format": self.source_format,
            "currency": self.currency,
            "account": self.account,
            "opening_balance": (
                str(self.opening_balance) if self.opening_balance is not None else None
            ),
            "closing_balance": (
                str(self.closing_balance) if self.closing_balance is not None else None
            ),
            "transactions": [item.to_dict() for item in self.transactions],
            "notes": list(self.notes),
        }
