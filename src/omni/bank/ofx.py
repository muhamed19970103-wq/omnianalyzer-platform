"""OFX (Open Financial Exchange) statements, versions 1 and 2.

OFX 1.x is SGML: tags are not closed, and a value ends at the end of its line.
OFX 2.x is well-formed XML with the same tag names. One tolerant scan reads
both, because the facts sit in the same tags either way. The scan never guesses:
a transaction block without an amount or a date is a broken statement, not a
transaction with a zero.
"""

from __future__ import annotations

import re
from datetime import date as _date

from omni.bank.model import BankTransaction, StatementError, StatementRead, money

_POSTED_DATE_DIGITS = 8
TRANSACTION_BLOCK = re.compile(r"<STMTTRN>(.*?)(?:</STMTTRN>|(?=<STMTTRN>)|$)", re.DOTALL)
TAG = re.compile(r"<([A-Za-z0-9_.]+)>([^<\r\n]*)")
CURDEF = re.compile(r"<CURDEF>([A-Z]{3})")
ACCTID = re.compile(r"<ACCTID>([^<\r\n]+)")
BALANCE = re.compile(r"<LEDGERBAL>.*?<BALAMT>([-0-9.,]+)", re.DOTALL)


def _tag(block: str, name: str) -> str:
    match = re.search(rf"<{name}>([^<\r\n]*)", block)
    return match.group(1).strip() if match else ""


def _posted_date(raw: str, *, index: int) -> _date:
    digits = re.sub(r"[^0-9]", "", raw)[:8]
    if len(digits) < _POSTED_DATE_DIGITS:
        raise StatementError(
            "a transaction carries no readable posting date",
            code="OMNI-BNK-003",
            context={"format": "ofx", "transaction": index, "DTPOSTED": raw[:20]},
        )
    return _date(int(digits[0:4]), int(digits[4:6]), int(digits[6:8]))


def _ofx_amount(text: str, *, what: str) -> str:
    """An OFX amount, or a refusal when it is written in another locale's convention.

    OFX amounts are dot decimals and carry no thousands separator. Stripping a
    comma as if it grouped thousands turns ``1500,00`` into ``150000``, a
    hundredfold error nothing downstream can see.
    """
    cleaned = text.strip()
    if "," in cleaned:
        raise StatementError(
            f"{what} is written with a decimal comma; OFX writes the decimal point",
            code="OMNI-BNK-005",
            context={"what": what, "value": cleaned[:80]},
        )
    return cleaned


def read_ofx(text: str) -> StatementRead:
    """Read an OFX statement into the shared shape."""
    if "<OFX>" not in text.upper():
        raise StatementError(
            "the file has no OFX header, so it is not an OFX statement",
            code="OMNI-BNK-002",
            context={"format": "ofx"},
        )
    upper = text.upper()
    if "</OFX>" not in upper:
        raise StatementError(
            "the OFX statement ends without its closing tag: the file is truncated",
            code="OMNI-BNK-002",
            context={"format": "ofx", "reason": "truncated"},
        )

    currency_match = CURDEF.search(text)
    currency = currency_match.group(1) if currency_match else ""
    account_match = ACCTID.search(text)
    account = account_match.group(1).strip() if account_match else ""
    balance_match = BALANCE.search(text)
    closing = (
        money(_ofx_amount(balance_match.group(1), what="ledger balance"), what="ledger balance")
        if balance_match
        else None
    )

    transactions: list[BankTransaction] = []
    for index, block in enumerate(TRANSACTION_BLOCK.findall(text), start=1):
        raw_amount = _tag(block, "TRNAMT")
        if not raw_amount:
            raise StatementError(
                "a transaction has no amount",
                code="OMNI-BNK-003",
                context={"format": "ofx", "transaction": index, "missing": "TRNAMT"},
            )
        what = f"transaction {index} amount"
        amount = money(_ofx_amount(raw_amount, what=what), what=what)
        debit = -amount if amount < 0 else None
        credit = amount if amount > 0 else None
        description = _tag(block, "NAME") or _tag(block, "MEMO")
        transactions.append(
            BankTransaction(
                date=_posted_date(_tag(block, "DTPOSTED"), index=index),
                description=" ".join(description.split()),
                debit=debit,
                credit=credit,
                reference=_tag(block, "FITID"),
                currency=currency,
                source_format="ofx",
            )
        )

    return StatementRead(
        source_format="ofx",
        currency=currency,
        account=account,
        closing_balance=closing,
        transactions=tuple(transactions),
        notes=("OFX amounts carry their own sign; a negative amount is a debit",),
    )
