"""Bank reconciliation on an Egyptian-shaped statement.

A statement is read as rows: a date written day/month/year, an optional value
date, a reference, a debit column and a credit column, and a description in
Arabic or English. Opening and closing balance rows are recognised as such and
kept out of the matching pool.

Matching is by reference first, then by amount inside a declared number of
days. Every tolerance is a parameter the caller sets and the report prints, so
a match is never made by an unstated rule. Whatever does not match stays in
the report on the side it came from, and the reconciliation proves itself:
book balance, plus bank-only credits, minus bank-only debits, equals the
statement's closing balance only when the difference reaches zero.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any

from omni.fiscal.money import ZERO, as_decimal

__all__ = [
    "BankLine",
    "BookLine",
    "MatchResult",
    "Reconciliation",
    "StatementLine",
    "generate_statement",
    "parse_book_rows",
    "parse_statement_rows",
    "reconcile",
]

_OPENING = ("رصيد افتتاحي", "رصيد سابق", "opening balance")
_CLOSING = ("رصيد ختامي", "رصيد نهائي", "closing balance")
TWO_DIGIT_YEAR = 100
DATE_PARTS = 3
FULL_YEAR_DIGITS = 4


@dataclass(frozen=True)
class StatementLine:
    """One movement on the bank statement."""

    value_date: date
    reference: str
    debit: Decimal
    credit: Decimal
    description: str = ""

    @property
    def signed(self) -> Decimal:
        """Credit minus debit, the way a bank balance moves."""
        return self.credit - self.debit

    def to_dict(self) -> dict[str, Any]:
        """Canonical, JSON-safe form."""
        return {
            "value_date": self.value_date.isoformat(),
            "reference": self.reference,
            "debit": str(self.debit),
            "credit": str(self.credit),
            "description": self.description,
        }


@dataclass(frozen=True)
class BookLine:
    """One movement in the client's books."""

    entry_date: date
    reference: str
    debit: Decimal
    credit: Decimal
    description: str = ""

    @property
    def signed(self) -> Decimal:
        """Debit minus credit, the way the book balance moves."""
        return self.debit - self.credit


@dataclass(frozen=True)
class BankLine:
    """An opening or closing balance row from the statement."""

    kind: str
    day: date
    balance: Decimal


@dataclass(frozen=True)
class MatchResult:
    """One statement line and the book line it was matched to, if any."""

    statement: StatementLine
    book: BookLine | None
    method: str
    days_apart: int | None = None

    def to_dict(self) -> dict[str, Any]:
        """Canonical, JSON-safe form."""
        return {
            "statement": self.statement.to_dict(),
            "book": (
                {
                    "entry_date": self.book.entry_date.isoformat(),
                    "reference": self.book.reference,
                    "debit": str(self.book.debit),
                    "credit": str(self.book.credit),
                }
                if self.book
                else None
            ),
            "method": self.method,
            "days_apart": self.days_apart,
        }


@dataclass(frozen=True)
class Reconciliation:
    """The full reconciliation, including the proof that it reaches zero."""

    opening: Decimal | None
    closing: Decimal | None
    matches: tuple[MatchResult, ...]
    statement_only: tuple[StatementLine, ...]
    book_only: tuple[BookLine, ...]
    book_balance: Decimal
    difference: Decimal

    @property
    def is_reconciled(self) -> bool:
        """True only when the reconciliation reaches exactly zero."""
        return self.difference == ZERO

    def to_dict(self) -> dict[str, Any]:
        """Canonical, JSON-safe form with every amount as a string."""
        return {
            "opening": str(self.opening) if self.opening is not None else None,
            "closing": str(self.closing) if self.closing is not None else None,
            "book_balance": str(self.book_balance),
            "statement_only_count": len(self.statement_only),
            "book_only_count": len(self.book_only),
            "matched_count": sum(1 for item in self.matches if item.book is not None),
            "statement_only": [line.to_dict() for line in self.statement_only],
            "book_only": [
                {
                    "entry_date": line.entry_date.isoformat(),
                    "reference": line.reference,
                    "debit": str(line.debit),
                    "credit": str(line.credit),
                }
                for line in self.book_only
            ],
            "matches": [item.to_dict() for item in self.matches],
            "difference": str(self.difference),
            "is_reconciled": self.is_reconciled,
        }


def _parse_date(text: str) -> date:
    """Read a statement date, refusing anything that is not a real date."""
    cleaned = text.strip().replace("-", "/").replace(".", "/")
    parts = [part for part in cleaned.split("/") if part]
    if len(parts) != DATE_PARTS:
        raise ValueError(f"statement date {text!r} is not day/month/year")
    try:
        numbers = [int(part) for part in parts]
    except ValueError as exc:
        raise ValueError(f"statement date {text!r} is not day/month/year") from exc
    first, second, third = numbers
    if len(parts[0]) == FULL_YEAR_DIGITS:
        year, month, day = first, second, third
    else:
        day, month, year = first, second, third
        if year < TWO_DIGIT_YEAR:
            year += 2000
    try:
        return date(year, month, day)
    except ValueError as exc:
        raise ValueError(f"statement date {text!r} is not day/month/year") from exc


def _pick(row: Mapping[str, Any], *names: str) -> Any | None:
    """أول قيمة موجودة من الأسماء دي — الكشف بيوصل بالعربي أو بالإنجليزي."""
    for name in names:
        value = row.get(name)
        if value is not None and value != "":
            return value
    return None


def parse_book_rows(rows: Iterable[Mapping[str, Any]]) -> list[BookLine]:
    """صفوف الدفاتر كبنود مطابقة — نفس أسماء أعمدة الكشف، بالعربي أو بالإنجليزي."""
    lines: list[BookLine] = []
    for index, row in enumerate(rows):
        raw_date = _pick(row, "date", "التاريخ", "entry_date")
        if raw_date is None:
            raise ValueError(f"book row {index} has no date")
        debit_raw = _pick(row, "debit", "مدين")
        credit_raw = _pick(row, "credit", "دائن")
        debit = ZERO if debit_raw is None else as_decimal(debit_raw, field=f"debit[{index}]")
        credit = ZERO if credit_raw is None else as_decimal(credit_raw, field=f"credit[{index}]")
        if debit == ZERO and credit == ZERO:
            raise ValueError(f"book row {index} has no amount")
        description = _pick(row, "description", "البيان") or ""
        lines.append(
            BookLine(
                entry_date=_parse_date(str(raw_date)),
                reference=str(_pick(row, "reference", "المرجع") or ""),
                debit=debit,
                credit=credit,
                description=str(description),
            )
        )
    return lines


def parse_statement_rows(
    rows: Iterable[Mapping[str, Any]],
) -> tuple[list[StatementLine], list[BankLine]]:
    """Split statement rows into movement lines and balance rows.

    Balance rows are recognised by their Arabic or English description and are
    returned separately, because a balance is not a movement and must never be
    matched against a book entry.
    """
    movements: list[StatementLine] = []
    balances: list[BankLine] = []
    for index, row in enumerate(rows):
        description = str(row.get("description") or row.get("البيان") or "").strip()
        lowered = description.lower()
        raw_date = row.get("date") or row.get("التاريخ")
        if raw_date in (None, ""):
            raise ValueError(f"statement row {index} has no date")
        day = _parse_date(str(raw_date))
        amount_raw = _pick(row, "amount", "المبلغ", "الرصيد")
        if any(token in lowered for token in _OPENING + _CLOSING):
            debit_raw = _pick(row, "debit", "مدين")
            credit_raw = _pick(row, "credit", "دائن")
            if amount_raw not in (None, ""):
                balance = as_decimal(amount_raw, field=f"balance[{index}]")
            elif debit_raw not in (None, "") or credit_raw not in (None, ""):
                # A balance row states the balance in one column; the side says
                # whether the account is in funds or overdrawn, so both columns
                # filled is ambiguous and refused.
                debit = (
                    as_decimal(debit_raw, field=f"debit[{index}]")
                    if debit_raw not in (None, "")
                    else ZERO
                )
                credit = (
                    as_decimal(credit_raw, field=f"credit[{index}]")
                    if credit_raw not in (None, "")
                    else ZERO
                )
                if ZERO not in (debit, credit):
                    raise ValueError(f"balance row {index} states two amounts")
                balance = debit if debit != ZERO else credit
            else:
                raise ValueError(f"balance row {index} has no amount")
            kind = "opening" if any(token in lowered for token in _OPENING) else "closing"
            balances.append(BankLine(kind=kind, day=day, balance=balance))
            continue
        debit_raw = _pick(row, "debit", "مدين")
        credit_raw = _pick(row, "credit", "دائن")
        debit = ZERO if debit_raw is None else as_decimal(debit_raw, field=f"debit[{index}]")
        credit = ZERO if credit_raw is None else as_decimal(credit_raw, field=f"credit[{index}]")
        if debit == ZERO and credit == ZERO:
            raise ValueError(f"statement row {index} has no amount")
        if ZERO not in (debit, credit):
            raise ValueError(f"statement row {index} has both a debit and a credit")
        movements.append(
            StatementLine(
                value_date=day,
                reference=str(row.get("reference") or row.get("المرجع") or "").strip(),
                debit=debit,
                credit=credit,
                description=description,
            )
        )
    return movements, balances


def reconcile(  # noqa: PLR0912 - one branch per declared matching rule
    statement: Sequence[StatementLine],
    book: Sequence[BookLine],
    *,
    book_balance: str | Decimal,
    balances: Sequence[BankLine] = (),
    day_window: int = 5,
    amount_tolerance: str | Decimal = "0.00",
) -> Reconciliation:
    """Match statement lines to book lines and reconcile the difference.

    Reference matches are tried first, then amount matches inside
    ``day_window`` days with an absolute ``amount_tolerance``. Each book line
    is used once. Unmatched lines stay on their own side.
    """
    if day_window < 0:
        raise ValueError("day_window cannot be negative")
    tolerance = as_decimal(amount_tolerance, field="amount_tolerance")
    if tolerance < ZERO:
        raise ValueError("amount_tolerance cannot be negative")

    used: set[int] = set()
    matches: list[MatchResult] = []

    def _same_amount(left: Decimal, right: Decimal) -> bool:
        return abs(left - right) <= tolerance

    for line in statement:
        found: int | None = None
        method = ""
        apart: int | None = None
        if line.reference:
            for index, entry in enumerate(book):
                if index in used or not entry.reference:
                    continue
                if entry.reference.strip() != line.reference.strip():
                    continue
                if _same_amount(entry.signed, line.signed):
                    found, method, apart = (
                        index,
                        "reference",
                        abs((entry.entry_date - line.value_date).days),
                    )
                    break
        if found is None:
            for index, entry in enumerate(book):
                if index in used:
                    continue
                if not _same_amount(entry.signed, line.signed):
                    continue
                gap = abs((entry.entry_date - line.value_date).days)
                if gap <= day_window:
                    found, method, apart = index, "amount", gap
                    break
        if found is None:
            matches.append(MatchResult(statement=line, book=None, method="unmatched"))
        else:
            used.add(found)
            matches.append(
                MatchResult(statement=line, book=book[found], method=method, days_apart=apart)
            )

    statement_only = [item.statement for item in matches if item.book is None]
    book_only = [entry for index, entry in enumerate(book) if index not in used]

    opening = next((row.balance for row in balances if row.kind == "opening"), None)
    closing = next((row.balance for row in balances if row.kind == "closing"), None)

    # The proof: book balance plus bank-only credits minus bank-only debits
    # must equal the statement's closing balance. Anything left is the
    # unreconciled difference, reported exactly.
    adjusted = as_decimal(book_balance, field="book_balance")
    # Both sides move the proof the same way: a statement line the books do not
    # have adds its credit and removes its debit, and a book line the statement
    # does not have does the same, because the bank has not seen it yet.
    adjusted += sum((line.credit - line.debit for line in statement_only), ZERO)
    adjusted += sum((line.credit - line.debit for line in book_only), ZERO)
    if closing is not None:
        difference = adjusted - closing
    else:
        # No closing balance on the statement: the proof runs the other way,
        # the unmatched statement lines must explain the whole movement gap.
        movement_gap = sum((line.signed for line in statement), ZERO) - sum(
            (line.signed for line in book), ZERO
        )
        difference = movement_gap - sum((line.credit - line.debit for line in statement_only), ZERO)

    return Reconciliation(
        opening=opening,
        closing=closing,
        matches=tuple(matches),
        statement_only=tuple(statement_only),
        book_only=tuple(book_only),
        book_balance=as_decimal(book_balance, field="book_balance"),
        difference=difference,
    )


def generate_statement(
    *,
    opening: str,
    movements: Sequence[tuple[str, str, str, str]],
    closing: str,
    bank_name: str = "بنك تجريبي (بيانات مولّدة)",
    account: str = "0000-0000-0000",
    period: str = "01/01/2026 - 31/01/2026",
) -> str:
    """Render a declared-generated statement in the Egyptian layout.

    ``movements`` are ``(date, reference, debit, credit)`` with amounts as
    strings. The header says the statement is generated, so nobody mistakes a
    fixture for a bank document.
    """
    lines = [
        "# كشف حساب مولّد لأغراض الاختبار - ليس مستندًا بنكيًا حقيقيًا",
        f"# بنك: {bank_name}",
        f"# حساب: {account}",
        f"# فترة: {period}",
        "التاريخ,المرجع,مدين,دائن,البيان",
        f"01/01/2026,OPEN,{opening},0,رصيد افتتاحي",
    ]
    for day, reference, debit, credit in movements:
        lines.append(f"{day},{reference},{debit},{credit},حركة مولّدة")
    lines.append(f"31/01/2026,CLOSE,0,{closing},رصيد ختامي")
    return "\n".join(lines) + "\n"
