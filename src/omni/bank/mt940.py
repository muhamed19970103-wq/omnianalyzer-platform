"""MT940 (SWIFT) statements, the format most bank portals still export.

The file is a flat list of ``:NNx:`` tags. The movements live on ``:61:`` lines
and their text on the ``:86:`` lines that follow, which is why a reader cannot
look at a ``:61:`` line alone. A statement without its closing balance tag is
treated as truncated rather than read as a short statement.
"""

from __future__ import annotations

import re
from datetime import date as _date
from decimal import Decimal

from omni.bank.model import BankTransaction, StatementError, StatementRead, money

TAG_LINE = re.compile(r"^:(\d{2}[A-Z]?):(.*)$")
LINE_61 = re.compile(
    r"^(?P<value>\d{6})(?P<entry>\d{4})?(?P<reversal>RC|RD)?"
    r"(?P<mark>[CD])(?P<funds>[A-Z])?(?P<amount>\d+(?:,\d+)?)"
    r"(?P<type>N[A-Z]{3})?(?P<rest>.*)$"
)
BALANCE = re.compile(r"^(?P<mark>[CD])(?P<date>\d{6})(?P<currency>[A-Z]{3})(?P<amount>[\d,]+)$")


def _strip_envelope(text: str) -> str:
    """Drop the SWIFT block envelope: {1:...}{2:...}{4: at the top, -} at the end."""
    without_blocks = re.sub(r"\{[0-9]:[^}\n]*\}", "", text)
    return without_blocks.replace("-}", "").replace("{4:", "")


def _tags(text: str) -> list[tuple[str, list[str]]]:
    tags: list[tuple[str, list[str]]] = []
    for line in _strip_envelope(text).splitlines():
        if not line.strip():
            continue
        match = TAG_LINE.match(line)
        if match:
            tags.append((match.group(1), [match.group(2)]))
        elif tags:
            tags[-1][1].append(line)
    return tags


def _swift_date(raw: str, *, what: str) -> _date:
    try:
        year = int(raw[0:2])
        return _date(2000 + year, int(raw[2:4]), int(raw[4:6]))
    except (ValueError, IndexError) as exc:
        raise StatementError(
            f"{what} is not a readable date",
            code="OMNI-BNK-003",
            context={"format": "mt940", "what": what, "value": raw[:12]},
        ) from exc


def _balance(payload: str, *, what: str) -> tuple[Decimal, str]:
    match = BALANCE.match(payload.strip())
    if not match:
        raise StatementError(
            f"{what} does not follow the MT940 balance shape",
            code="OMNI-BNK-002",
            context={"format": "mt940", "what": what, "value": payload[:40]},
        )
    amount = money(match.group("amount").replace(",", "."), what=what)
    if match.group("mark") == "D":
        amount = -amount
    return amount, match.group("currency")


def read_mt940(text: str) -> StatementRead:
    """Read an MT940 statement into the shared shape."""
    tags = _tags(text)
    names = {name for name, _ in tags}
    if not tags or ":20:" not in {f":{name}:" for name in names}:
        raise StatementError(
            "the file has no MT940 tag structure (:20: is missing)",
            code="OMNI-BNK-002",
            context={"format": "mt940"},
        )
    if ":62F:" not in {f":{name}:" for name in names} and ":62M:" not in {
        f":{name}:" for name in names
    }:
        raise StatementError(
            "the statement ends without its closing balance (:62F:), so it is truncated",
            code="OMNI-BNK-002",
            context={"format": "mt940", "reason": "truncated"},
        )

    account = ""
    opening = None
    closing = None
    currency = ""
    notes: list[str] = []
    transactions: list[BankTransaction] = []
    pending: dict[str, object] | None = None

    for name, lines in tags:
        payload = "".join(lines).strip()
        if name == "25":
            account = payload
        elif name in {"60F", "60M"}:
            opening, currency = _balance(payload, what="opening balance")
        elif name in {"62F", "62M"}:
            closing, currency = _balance(payload, what="closing balance")
        elif name == "61":
            if pending is not None:
                transactions.append(BankTransaction(**pending))  # type: ignore[arg-type]
            match = LINE_61.match(payload)
            if not match:
                raise StatementError(
                    "a statement line (:61:) does not follow the MT940 shape",
                    code="OMNI-BNK-002",
                    context={"format": "mt940", "line": payload[:60]},
                )
            amount = money(match.group("amount").replace(",", "."), what="statement line amount")
            debit = amount if match.group("mark") == "D" else None
            credit = amount if match.group("mark") == "C" else None
            if match.group("reversal"):
                debit, credit = credit, debit
                notes.append("a reversal flag (RC/RD) swapped debit and credit on one line")
            pending = {
                "date": _swift_date(match.group("value"), what="value date"),
                "description": "",
                "debit": debit,
                "credit": credit,
                "reference": match.group("rest").lstrip("/").strip(),
                "currency": currency,
                "source_format": "mt940",
            }
        elif name == "86" and pending is not None:
            text_line = " ".join(payload.split())
            current = str(pending["description"])
            pending["description"] = f"{current} {text_line}".strip()

    if pending is not None:
        transactions.append(BankTransaction(**pending))  # type: ignore[arg-type]

    return StatementRead(
        source_format="mt940",
        currency=currency,
        account=account,
        opening_balance=opening,
        closing_balance=closing,
        transactions=tuple(transactions),
        notes=tuple(notes),
    )
