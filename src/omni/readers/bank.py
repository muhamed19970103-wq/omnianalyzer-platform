"""Bank statement readers: OFX (SGML 1.x and XML 2.x), MT940 and CAMT.053.

Every amount is a ``Decimal`` built from the text in the file. A statement
carries its opening and closing balance so the reader can prove the lines add
up instead of assuming they do.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from defusedxml import ElementTree as SafeET

from omni.readers.ooxml import ReaderError


@dataclass(slots=True)
class StatementLine:
    """One movement on a statement."""

    value_date: str
    amount: Decimal
    direction: str
    currency: str | None = None
    reference: str | None = None
    counterparty: str | None = None
    description: str | None = None
    balance_after: Decimal | None = None
    type_code: str | None = None

    def signed(self) -> Decimal:
        """Signed."""
        return self.amount if self.direction == "credit" else -self.amount


@dataclass(slots=True)
class Statement:
    """A parsed statement with its own balance check."""

    fmt: str
    account: str | None = None
    currency: str | None = None
    reference: str | None = None
    opening_balance: Decimal | None = None
    closing_balance: Decimal | None = None
    lines: list[StatementLine] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def movement(self) -> Decimal:
        """Movement."""
        return sum((line.signed() for line in self.lines), Decimal("0"))

    def computed_closing(self) -> Decimal | None:
        """Computed closing."""
        if self.opening_balance is None:
            return None
        return self.opening_balance + self.movement()

    def balance_matches(self) -> bool | None:
        """Balance matches."""
        computed = self.computed_closing()
        if computed is None or self.closing_balance is None:
            return None
        return computed == self.closing_balance

    def balance_delta(self) -> Decimal | None:
        """Balance delta."""
        computed = self.computed_closing()
        if computed is None or self.closing_balance is None:
            return None
        return self.closing_balance - computed


def _amount(text: str, *, comma_decimal: bool, context: dict[str, Any]) -> Decimal:
    """Amount, read under the format's own convention or refused.

    The convention belongs to the format, not to the machine: ISO 20022 (CAMT.053)
    and OFX write the decimal point, SWIFT MT940 writes the decimal comma. Neither
    allows a thousands separator. So ``1500,00`` in a CAMT file is not "150000",
    and it is not "1500.00" guessed from the digits either: it is a file that
    disagrees with its own standard, and the reader says so.

    Guessing here is worse than refusing. The old code stripped the comma as a
    thousands separator, so every amount in a comma-decimal file came out a
    hundred times too large, and the statement's own balance check agreed,
    because every line had been scaled the same way.
    """
    cleaned = text.strip().replace("\xa0", "").replace(" ", "")
    decimal_mark = "," if comma_decimal else "."
    foreign = "." if comma_decimal else ","
    if foreign in cleaned or cleaned.count(decimal_mark) > 1:
        raise ReaderError(
            "an amount is written with the decimal separator of another locale",
            code="OMNI-RDR-074",
            context={**context, "text": text[:40]},
        )
    try:
        return Decimal(cleaned.replace(",", "."))
    except InvalidOperation as exc:
        raise ReaderError(
            "an amount in the statement is not a number",
            code="OMNI-RDR-051",
            context={**context, "text": text[:40]},
        ) from exc


def _read_text(path: Path) -> str:
    """Read text."""
    if not path.exists():
        raise ReaderError(
            "the statement file does not exist", code="OMNI-RDR-050", context={"path": str(path)}
        )
    raw = path.read_bytes()
    for encoding in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise ReaderError(
        "the statement text could not be decoded",
        code="OMNI-RDR-052",
        context={"path": str(path)},
    )


# ----------------------------------------------------------------------------- OFX

_OFX_TAG = re.compile(r"<([A-Za-z0-9_.]+)>([^<\r\n]*)")
_OFX_DATE = re.compile(r"^(\d{8})")


def _ofx_fields(block: str) -> dict[str, str]:
    """Ofx fields."""
    return {name.upper(): value.strip() for name, value in _OFX_TAG.findall(block)}


def _ofx_date(value: str) -> str:
    """Ofx date."""
    match = _OFX_DATE.match(value.strip())
    if not match:
        raise ReaderError(
            "an OFX date is not in YYYYMMDD form", code="OMNI-RDR-053", context={"text": value[:20]}
        )
    raw = match.group(1)
    return f"{raw[0:4]}-{raw[4:6]}-{raw[6:8]}"


def read_ofx(path: Path) -> Statement:
    """Read ofx."""
    text = _read_text(path)
    if "OFXHEADER" not in text and "<OFX>" not in text.upper():
        raise ReaderError(
            "the file is not an OFX document", code="OMNI-RDR-054", context={"path": str(path)}
        )
    statement = Statement(fmt="ofx")
    curdef = re.search(r"<CURDEF>([^<\r\n]*)", text, re.IGNORECASE)
    if curdef:
        statement.currency = curdef.group(1).strip()
    account = re.search(r"<BANKACCTFROM>(.*?)</BANKACCTFROM>", text, re.IGNORECASE | re.DOTALL)
    if account:
        fields = _ofx_fields(account.group(1))
        statement.account = fields.get("ACCTID")
    elif _OFX_TAG.search(text):
        statement.warnings.append("no BANKACCTFROM block")
    ledger = re.search(r"<LEDGERBAL>(.*?)</LEDGERBAL>", text, re.IGNORECASE | re.DOTALL)
    if ledger:
        fields = _ofx_fields(ledger.group(1))
        if "BALAMT" in fields:
            statement.closing_balance = _amount(
                fields["BALAMT"], comma_decimal=False, context={"field": "LEDGERBAL"}
            )
    for block in re.findall(r"<STMTTRN>(.*?)</STMTTRN>", text, re.IGNORECASE | re.DOTALL):
        fields = _ofx_fields(block)
        amount = _amount(fields.get("TRNAMT", ""), comma_decimal=False, context={"field": "TRNAMT"})
        direction = "credit" if amount >= 0 else "debit"
        statement.lines.append(
            StatementLine(
                value_date=_ofx_date(fields.get("DTPOSTED", "")),
                amount=abs(amount),
                direction=direction,
                currency=statement.currency,
                reference=fields.get("FITID"),
                counterparty=fields.get("NAME"),
                description=fields.get("MEMO"),
                type_code=fields.get("TRNTYPE"),
            )
        )
    if not statement.lines:
        raise ReaderError(
            "the OFX document has no statement transactions",
            code="OMNI-RDR-055",
            context={"path": str(path)},
        )
    return statement


# --------------------------------------------------------------------------- MT940

_MT940_BALANCE = re.compile(r"^(?P<mark>[CD])(?P<date>\d{6})(?P<ccy>[A-Z]{3})(?P<amount>[-\d,.]+)$")
_MT940_LINE = re.compile(
    r"^(?P<vdate>\d{6})(?P<edate>\d{4})?(?P<mark>[CD])(?P<amount>[\d,]+)(?P<rest>.*)$"
)


def _mt940_tag(text: str, tag: str) -> str | None:
    """Mt940 tag."""
    pattern = re.compile(rf"^:{tag}:(.*?)(?=^:\d|\Z)", re.MULTILINE | re.DOTALL)
    match = pattern.search(text)
    if not match:
        return None
    return " ".join(part.strip() for part in match.group(1).strip().splitlines() if part.strip())


def read_mt940(path: Path) -> Statement:
    """Read mt940."""
    text = _read_text(path)
    if not re.search(r"^:20:", text, re.MULTILINE):
        raise ReaderError(
            "the file is not an MT940 statement", code="OMNI-RDR-056", context={"path": str(path)}
        )
    statement = Statement(fmt="mt940", reference=_mt940_tag(text, "20"))
    account = _mt940_tag(text, "25")
    if account:
        statement.account = account.split("/")[0]
    opening = _mt940_tag(text, "60F") or _mt940_tag(text, "60M")
    if opening:
        match = _MT940_BALANCE.match(opening.replace(" ", ""))
        if not match:
            raise ReaderError(
                "the opening balance line is not in MT940 form",
                code="OMNI-RDR-057",
                context={"text": opening[:40]},
            )
        statement.currency = match.group("ccy")
        statement.opening_balance = _amount(
            match.group("amount"), comma_decimal=True, context={"field": "60F"}
        )
        if match.group("mark") == "D":
            statement.opening_balance = -statement.opening_balance
    closing = _mt940_tag(text, "62F") or _mt940_tag(text, "62M")
    if closing:
        match = _MT940_BALANCE.match(closing.replace(" ", ""))
        if match:
            value = _amount(match.group("amount"), comma_decimal=True, context={"field": "62F"})
            statement.closing_balance = -value if match.group("mark") == "D" else value
    for body in re.findall(r"^:61:(.*?)(?=^:\d|\Z)", text, re.MULTILINE | re.DOTALL):
        line = body.strip().splitlines()[0].strip()
        match = _MT940_LINE.match(line)
        if not match:
            raise ReaderError(
                "a statement line is not in MT940 form",
                code="OMNI-RDR-058",
                context={"text": line[:40]},
            )
        rest = match.group("rest")
        type_code = rest[:4].strip() if rest else None
        reference = rest[4:].strip() or None
        statement.lines.append(
            StatementLine(
                value_date=f"20{match.group('vdate')[0:2]}-{match.group('vdate')[2:4]}-{match.group('vdate')[4:6]}",
                amount=_amount(match.group("amount"), comma_decimal=True, context={"field": "61"}),
                direction="credit" if match.group("mark") == "C" else "debit",
                currency=statement.currency,
                reference=reference,
                type_code=type_code,
            )
        )
    info_lines = re.findall(r"^:86:(.*?)(?=^:\d|\Z)", text, re.MULTILINE | re.DOTALL)
    for index, body in enumerate(info_lines):
        description = " ".join(part.strip() for part in body.strip().splitlines() if part.strip())
        if index < len(statement.lines):
            statement.lines[index].description = description
    if not statement.lines:
        raise ReaderError(
            "the MT940 statement has no statement lines",
            code="OMNI-RDR-059",
            context={"path": str(path)},
        )
    return statement


# ------------------------------------------------------------------------ CAMT.053


def _local(tag: str) -> str:
    """Local."""
    return tag.rsplit("}", 1)[-1]


def _child(element: Any, name: str) -> Any | None:
    """Child."""
    for child in list(element):
        if _local(child.tag) == name:
            return child
    return None


def _chain(element: Any, *names: str) -> Any | None:
    """Chain."""
    node = element
    for name in names:
        if node is None:
            return None
        node = _child(node, name)
    return node


def _value(element: Any, *names: str) -> str | None:
    """Value."""
    node = _chain(element, *names)
    if node is None or node.text is None:
        return None
    return str(node.text).strip()


def _camt_amount(element: Any, name: str, context: dict[str, Any]) -> Decimal | None:
    """Camt amount."""
    node = _child(element, name)
    if node is None or node.text is None:
        return None
    return _amount(node.text, comma_decimal=False, context=context)


def read_camt(path: Path) -> Statement:  # noqa: PLR0912 - one branch per CAMT element
    """Read a CAMT.053 statement."""
    if not path.exists():
        raise ReaderError(
            "the statement file does not exist", code="OMNI-RDR-050", context={"path": str(path)}
        )
    try:
        root = SafeET.parse(str(path)).getroot()
    except Exception as exc:  # a malformed document is reported, not raised raw
        raise ReaderError(
            "the CAMT document could not be parsed",
            code="OMNI-RDR-052",
            context={"path": str(path), "reason": type(exc).__name__},
        ) from exc
    statements = [node for node in root.iter() if _local(node.tag) == "Stmt"]
    if not statements:
        raise ReaderError(
            "the CAMT document has no statement", code="OMNI-RDR-056", context={"path": str(path)}
        )
    node = statements[0]
    statement = Statement(fmt="camt.053", reference=_value(node, "Id"))
    account = _value(node, "Acct", "Id", "IBAN") or _value(node, "Acct", "Id", "Othr", "Id")
    statement.account = account
    for balance in [child for child in list(node) if _local(child.tag) == "Bal"]:
        code = _value(balance, "Tp", "CdOrPrtry", "Cd")
        amount = _camt_amount(balance, "Amt", {"field": "Bal/Amt"})
        if amount is None:
            continue
        if _value(balance, "CdtDbtInd") == "DBIT":
            amount = -amount
        currency_node = _child(balance, "Amt")
        if currency_node is not None and "Ccy" in currency_node.attrib:
            statement.currency = currency_node.attrib["Ccy"]
        if code in {"OPBD", "PRCD"}:
            statement.opening_balance = amount
        elif code in {"CLBD", "ITBD"}:
            statement.closing_balance = amount
    for entry in [child for child in list(node) if _local(child.tag) == "Ntry"]:
        amount = _camt_amount(entry, "Amt", {"field": "Ntry/Amt"})
        if amount is None:
            continue
        direction = "credit" if _value(entry, "CdtDbtInd") == "CRDT" else "debit"
        amount_node = _child(entry, "Amt")
        currency = amount_node.attrib.get("Ccy") if amount_node is not None else None
        booking = _value(entry, "BookgDt", "Dt") or (_value(entry, "BookgDt", "DtTm") or "")[:10]
        details = _child(entry, "NtryDtls")
        reference = None
        counterparty = None
        description = None
        if details is not None:
            transaction = _child(details, "TxDtls")
            if transaction is not None:
                reference = _value(transaction, "Refs", "AcctSvcrRef")
                counterparty = _value(transaction, "RltdPties", "Dbtr", "Nm") or _value(
                    transaction, "RltdPties", "Cdtr", "Nm"
                )
                description = _value(transaction, "RemittanceInformation", "Unstructured")
        statement.lines.append(
            StatementLine(
                value_date=booking or "",
                amount=amount,
                direction=direction,
                currency=currency or statement.currency,
                reference=reference,
                counterparty=counterparty,
                description=description,
            )
        )
    if not statement.lines:
        raise ReaderError(
            "the CAMT statement has no entries",
            code="OMNI-RDR-059",
            context={"path": str(path)},
        )
    return statement


# ------------------------------------------------------------------------- dispatch


def detect_statement_format(path: Path) -> str:
    """Detect statement format."""
    text = _read_text(path)
    head = text[:4096].upper()
    if "OFXHEADER" in head or "<OFX>" in head:
        return "ofx"
    if re.search(r"^:20:", text, re.MULTILINE):
        return "mt940"
    if "CAMT" in head or "BkToCstmrStmt" in text:
        return "camt"
    raise ReaderError(
        "the statement format was not recognised",
        code="OMNI-RDR-054",
        context={"path": str(path)},
    )


def read_statement_file(path: Path) -> Statement:
    """A statement file read by the reader its own structure names.

    الاسم `read_statement_file` مش `read_statement`: `omni.bank.read` فيها دالة
    تانية اسمها `read_statement` بتاخد نص أو مسار وبترجّع `StatementRead`. الاتنين
    وظيفتين مختلفتين، والاسم الواحد كان بيخلي المستورد ما يعرفش مين فيهم معاه.
    """
    fmt = detect_statement_format(path)
    if fmt == "ofx":
        return read_ofx(path)
    if fmt == "mt940":
        return read_mt940(path)
    return read_camt(path)
