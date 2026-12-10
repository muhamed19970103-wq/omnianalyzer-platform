"""CAMT.053 (ISO 20022) statements, the XML banks are moving to.

The structure is deep and namespaced: Document > BkToCstmrStmt > Stmt > Ntry.
Namespaces change between banks, so the reader compares local tag names only.
An entry without an amount or a credit/debit indicator is a broken statement;
reading it as a zero would put a wrong number in front of an accountant.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from datetime import date as _date

from omni.bank.model import BankTransaction, StatementError, StatementRead, money

OPENING_CODES = {"OPBD", "PRCD", "ITBD"}
CLOSING_CODES = {"CLBD", "CLAV"}


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _find(element: ET.Element, path: str) -> ET.Element | None:
    """Find by local name along a slash separated path, ignoring namespaces."""
    current: ET.Element | None = element
    for step in path.split("/"):
        if current is None:
            return None
        current = next((child for child in current if _local(child.tag) == step), None)
    return current


def _text(element: ET.Element, path: str) -> str:
    found = _find(element, path)
    return (found.text or "").strip() if found is not None else ""


def _parse_date(raw: str, *, index: int) -> _date:
    try:
        return _date.fromisoformat(raw[:10])
    except ValueError as exc:
        raise StatementError(
            "an entry carries no readable booking date",
            code="OMNI-BNK-003",
            context={"format": "camt053", "entry": index, "value": raw[:20]},
        ) from exc


def read_camt053(text: str) -> StatementRead:
    """Read a CAMT.053 statement into the shared shape."""
    try:
        # A statement file is untrusted input; the parse is bounded to this string and
        # nothing is resolved from it: no external entities, no network.
        root = ET.fromstring(text)  # noqa: S314
    except ET.ParseError as exc:
        raise StatementError(
            "the CAMT.053 file is not well-formed XML",
            code="OMNI-BNK-002",
            context={"format": "camt053", "reason": str(exc)[:120]},
        ) from exc

    statements = [element for element in root.iter() if _local(element.tag) == "Stmt"]
    if not statements:
        raise StatementError(
            "the XML has no BkToCstmrStmt/Stmt element, so it is not a CAMT.053 statement",
            code="OMNI-BNK-002",
            context={"format": "camt053"},
        )

    transactions: list[BankTransaction] = []
    opening = None
    closing = None
    currency = ""
    account = ""
    notes: list[str] = []

    for statement in statements:
        currency = currency or _text(statement, "Acct/Ccy")
        account = account or _text(statement, "Acct/Id/IBAN") or _text(statement, "Acct/Id/Othr/Id")
        for balance in [child for child in statement if _local(child.tag) == "Bal"]:
            code = _text(balance, "Tp/Cd") or _text(balance, "Tp/CdOrPrtry/Cd")
            amount_element = _find(balance, "Amt")
            if amount_element is None or not code:
                continue
            amount = money((amount_element.text or "").strip(), what="balance amount")
            if _text(balance, "CdtDbtInd") == "DBIT":
                amount = -amount
            if code in OPENING_CODES and opening is None:
                opening = amount
            elif code in CLOSING_CODES:
                closing = amount

        entries = [child for child in statement if _local(child.tag) == "Ntry"]
        for index, entry in enumerate(entries, start=1):
            amount_element = _find(entry, "Amt")
            indicator = _text(entry, "CdtDbtInd")
            if amount_element is None or not indicator:
                raise StatementError(
                    "an entry has no amount or no credit/debit indicator",
                    code="OMNI-BNK-003",
                    context={
                        "format": "camt053",
                        "entry": index,
                        "missing": "Amt" if amount_element is None else "CdtDbtInd",
                    },
                )
            amount = money((amount_element.text or "").strip(), what=f"entry {index} amount")
            currency = currency or amount_element.get("Ccy", "")
            debit = amount if indicator == "DBIT" else None
            credit = amount if indicator == "CRDT" else None
            booked = _text(entry, "BookgDt/Dt") or _text(entry, "ValDt/Dt")
            description = (
                _text(entry, "NtryDtls/TxDtls/RmtInf/Ustrd")
                or _text(entry, "AddtlNtryInf")
                or _text(entry, "NtryDtls/TxDtls/AddtlTxInf")
            )
            transactions.append(
                BankTransaction(
                    date=_parse_date(booked, index=index),
                    description=" ".join(description.split()),
                    debit=debit,
                    credit=credit,
                    reference=_text(entry, "AcctSvcrRef") or _text(entry, "NtryRef"),
                    currency=currency,
                    source_format="camt053",
                )
            )

    if not currency:
        notes.append("the statement names no currency; amounts are kept as written")
    return StatementRead(
        source_format="camt053",
        currency=currency,
        account=account,
        opening_balance=opening,
        closing_balance=closing,
        transactions=tuple(transactions),
        notes=tuple(notes),
    )
