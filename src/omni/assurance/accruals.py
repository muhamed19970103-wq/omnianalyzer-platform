"""Accrual checks: an expense with no invoice needs an accrual, and every accrual reverses.

The month-end routine this replaces: for every expense posted without an invoice, confirm an
accrual exists; for every accrual from last month, confirm it was reversed this month; and when
the invoice finally arrives, confirm it matches the accrual that was held for it. Done by hand
this is a reconciliation per account per month, and the failure it hides is quiet: an expense
counted twice, or a liability that never clears.

Money is ``Decimal`` and every rule states the amount it compared, so the reviewer can check the
arithmetic instead of trusting the message.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Final

from omni.core.exceptions import OmniError

PIECE: Final[Decimal] = Decimal("0.01")

#: A year has twelve months, and December rolls into January.
MONTHS_IN_YEAR: Final[int] = 12


def _money(value: Any, *, field: str) -> Decimal:
    try:
        return Decimal(str(value))
    except (ArithmeticError, ValueError) as error:
        raise OmniError(
            f"{field} is not an amount: {value!r}",
            code="OMNI-ASS-011",
            context={"field": field, "value": str(value)},
        ) from error


def _round(value: Decimal) -> Decimal:
    return value.quantize(PIECE, rounding=ROUND_HALF_UP)


def next_period(period: str) -> str:
    """The month after ``YYYY-MM``, as ``YYYY-MM``."""
    try:
        year_text, month_text = period.split("-")
        year, month = int(year_text), int(month_text)
    except (ValueError, AttributeError) as error:
        raise OmniError(
            f"period must look like YYYY-MM, got {period!r}",
            code="OMNI-ASS-012",
            context={"period": str(period)},
        ) from error
    if not 1 <= month <= MONTHS_IN_YEAR:
        raise OmniError(
            f"period has no such month: {period!r}",
            code="OMNI-ASS-012",
            context={"period": str(period)},
        )
    year, month = (year + 1, 1) if month == MONTHS_IN_YEAR else (year, month + 1)
    return f"{year:04d}-{month:02d}"


#: What the file's headers may say for each field, English and Arabic.
EXPENSE_ALIASES: Final[dict[str, tuple[str, ...]]] = {
    "reference": ("reference", "ref", "document", "مرجع", "رقم المستند", "المستند"),
    "account": ("account", "account_code", "الحساب", "رقم الحساب", "كود الحساب"),
    "period": ("period", "month", "الفترة", "الشهر"),
    "amount": ("amount", "value", "المبلغ", "القيمة"),
    "invoice_reference": ("invoice_reference", "invoice", "فاتورة", "رقم الفاتورة"),
}

#: What the accruals file's headers may say.
ACCRUAL_ALIASES: Final[dict[str, tuple[str, ...]]] = {
    "reference": ("reference", "ref", "document", "مرجع", "رقم المستند"),
    "account": ("account", "account_code", "الحساب", "رقم الحساب"),
    "period": ("period", "month", "الفترة", "الشهر"),
    "amount": ("amount", "value", "المبلغ", "القيمة"),
    "reversed_in": ("reversed_in", "reversal_period", "شهر العكس", "فترة العكس"),
    "reversed_amount": ("reversed_amount", "reversal_amount", "مبلغ العكس"),
    "covers": (
        "covers",
        "covered_documents",
        "covered",
        "مراجع مغطاة",
        "المستندات المغطاة",
        "بيغطي",
    ),
}

#: What separates one covered document from the next inside a single cell.
COVER_SEPARATORS: Final[tuple[str, ...]] = (",", ";", "|", "،")

#: The fields each file cannot be read without.
EXPENSE_REQUIRED: Final[tuple[str, ...]] = ("reference", "account", "period", "amount")
ACCRUAL_REQUIRED: Final[tuple[str, ...]] = ("reference", "account", "period", "amount")


def _resolved(table: Any, aliases: dict[str, tuple[str, ...]]) -> dict[str, str | None]:
    names = {str(name).strip().lower(): str(name) for name in table.column_names}
    return {
        field: next((names[alias.lower()] for alias in options if alias.lower() in names), None)
        for field, options in aliases.items()
    }


def _column(table: Any, name: str | None) -> list[Any] | None:
    return None if name is None else list(table[name].to_pylist())


def looks_like_expenses(table: Any) -> bool:
    """Whether this table's headers are an expense list."""
    resolved = _resolved(table, EXPENSE_ALIASES)
    return all(resolved[field] is not None for field in EXPENSE_REQUIRED)


def looks_like_accruals(table: Any) -> bool:
    """Whether this table's headers are an accrual register."""
    resolved = _resolved(table, ACCRUAL_ALIASES)
    if not all(resolved[field] is not None for field in ACCRUAL_REQUIRED):
        return False
    return resolved["reversed_in"] is not None or resolved["reversed_amount"] is not None


def parse_covers(value: Any) -> tuple[str, ...]:
    """The document references one accrual cell covers, split on any separator the file uses."""
    if value is None:
        return ()
    text = str(value)
    for separator in COVER_SEPARATORS[1:]:
        text = text.replace(separator, COVER_SEPARATORS[0])
    return tuple(part.strip() for part in text.split(COVER_SEPARATORS[0]) if part.strip())


def expenses_from_table(table: Any) -> list[Expense]:
    """Read an expense list from an ingested spreadsheet table."""
    resolved = _resolved(table, EXPENSE_ALIASES)
    missing = [field for field in EXPENSE_REQUIRED if resolved[field] is None]
    if missing:
        raise OmniError(
            "the expense list is missing required columns: " + ", ".join(missing),
            code="OMNI-ASS-013",
            context={"missing": missing, "headers": list(table.column_names)},
        )
    required: dict[str, list[Any]] = {}
    for field in EXPENSE_REQUIRED:
        values = _column(table, resolved[field])
        assert values is not None  # checked above: the field resolved to a column  # noqa: S101
        required[field] = values
    invoices = _column(table, resolved["invoice_reference"])
    rows: list[Expense] = []
    for index in range(table.num_rows):
        invoice = None if invoices is None else invoices[index]
        rows.append(
            Expense(
                reference=str(required["reference"][index]),
                account=str(required["account"][index]),
                period=str(required["period"][index]),
                amount=_money(required["amount"][index], field="amount"),
                invoice_reference=None if invoice in (None, "") else str(invoice),
            )
        )
    return rows


def accruals_from_table(table: Any) -> list[Accrual]:
    """Read an accrual register from an ingested spreadsheet table."""
    resolved = _resolved(table, ACCRUAL_ALIASES)
    missing = [field for field in ACCRUAL_REQUIRED if resolved[field] is None]
    if missing:
        raise OmniError(
            "the accrual register is missing required columns: " + ", ".join(missing),
            code="OMNI-ASS-014",
            context={"missing": missing, "headers": list(table.column_names)},
        )
    required: dict[str, list[Any]] = {}
    for field in ACCRUAL_REQUIRED:
        values = _column(table, resolved[field])
        assert values is not None  # checked above: the field resolved to a column  # noqa: S101
        required[field] = values
    reversed_periods = _column(table, resolved["reversed_in"])
    reversed_amounts = _column(table, resolved["reversed_amount"])
    covered = _column(table, resolved["covers"])

    def optional(values: list[Any] | None, index: int) -> Any:
        return None if values is None else values[index]

    rows: list[Accrual] = []
    for index in range(table.num_rows):
        reversed_in = optional(reversed_periods, index)
        reversed_amount = optional(reversed_amounts, index)
        covers = parse_covers(optional(covered, index))
        rows.append(
            Accrual(
                reference=str(required["reference"][index]),
                account=str(required["account"][index]),
                period=str(required["period"][index]),
                amount=_money(required["amount"][index], field="amount"),
                reversed_in=None if reversed_in in (None, "") else str(reversed_in),
                reversed_amount=(
                    None
                    if reversed_amount in (None, "")
                    else _money(reversed_amount, field="reversed_amount")
                ),
                covers=covers,
            )
        )
    return rows


@dataclass(frozen=True, slots=True)
class Expense:
    """An expense posted in a period, with the invoice it arrived with (if any)."""

    reference: str
    account: str
    period: str
    amount: Decimal
    invoice_reference: str | None = None


@dataclass(frozen=True, slots=True)
class Accrual:
    """An accrual held at the end of a period, and the reversal booked against it."""

    reference: str
    account: str
    period: str
    amount: Decimal
    reversed_in: str | None = None
    reversed_amount: Decimal | None = None
    #: المراجع اللي الاستحقاق ده مغطّيها بالنص. فاضي معناها إن التغطية بالمبلغ.
    covers: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class AccrualFinding:
    """One accrual problem, with the amounts that produced it."""

    reference: str
    account: str
    period: str
    rule_id: str
    severity: str
    title_ar: str
    detail_ar: str
    expected: Decimal | None = None
    actual: Decimal | None = None
    difference: Decimal | None = None

    def to_dict(self) -> dict[str, Any]:
        """A JSON-ready view."""
        return {
            "reference": self.reference,
            "account": self.account,
            "period": self.period,
            "rule_id": self.rule_id,
            "severity": self.severity,
            "title_ar": self.title_ar,
            "detail_ar": self.detail_ar,
            "expected": None if self.expected is None else str(self.expected),
            "actual": None if self.actual is None else str(self.actual),
            "difference": None if self.difference is None else str(self.difference),
        }


@dataclass(frozen=True, slots=True)
class AccrualReport:
    """What the check found, and how much of it is money."""

    findings: tuple[AccrualFinding, ...]
    expenses_checked: int
    accruals_checked: int
    missing_total: Decimal
    unreversed_total: Decimal
    mismatch_total: Decimal

    @property
    def clean(self) -> bool:
        """Whether every expense is covered and every accrual reversed."""
        return not self.findings

    def to_dict(self) -> dict[str, Any]:
        """A JSON-ready view."""
        return {
            "clean": self.clean,
            "expenses_checked": self.expenses_checked,
            "accruals_checked": self.accruals_checked,
            "missing_total": str(self.missing_total),
            "unreversed_total": str(self.unreversed_total),
            "mismatch_total": str(self.mismatch_total),
            "findings": [finding.to_dict() for finding in self.findings],
        }


def check_accruals(
    expenses: list[Expense],
    accruals: list[Accrual],
    *,
    tolerance: Decimal = PIECE,
) -> AccrualReport:
    """Report the expenses with no accrual, the accruals never reversed, and the wrong amounts."""
    findings: list[AccrualFinding] = []
    missing_total = Decimal("0.00")
    unreversed_total = Decimal("0.00")
    mismatch_total = Decimal("0.00")

    unused = list(accruals)
    for expense in expenses:
        amount = _money(expense.amount, field="expense.amount")
        if expense.invoice_reference:
            continue
        # التغطية مش «فيه استحقاق على الحساب الشهر ده»: استحقاق واحد بمبلغ صغير
        # مايغطّيش كل مصاريف الحساب، وإلا العيب الحقيقي بيتخفي ورا استحقاق تاني.
        # A reference the file writes down is the accrual held for this expense, and covering
        # it does not spend the accrual: one covers cell may name several expenses, and the
        # second one must not be reported missing because the first was read. Only an amount
        # match spends an accrual, because two expenses of the same amount must not both be
        # covered by the single accrual that was held for one of them.
        named = next(
            (
                accrual
                for accrual in accruals
                if accrual.account == expense.account
                and accrual.period == expense.period
                and expense.reference in accrual.covers
            ),
            None,
        )
        if named is not None:
            continue
        covering = next(
            (
                accrual
                for accrual in unused
                if accrual.account == expense.account
                and accrual.period == expense.period
                and abs(_money(accrual.amount, field="accrual.amount") - amount) <= tolerance
            ),
            None,
        )
        if covering is not None:
            unused.remove(covering)
            continue
        missing_total += abs(amount)
        findings.append(
            AccrualFinding(
                reference=expense.reference,
                account=expense.account,
                period=expense.period,
                rule_id="ACCRUAL_MISSING",
                severity="خطأ",
                title_ar="مصروف بدون فاتورة وبدون استحقاق",
                detail_ar=(
                    f"المصروف {expense.reference} على الحساب {expense.account} في {expense.period} "
                    f"بمبلغ {_round(amount)} ومفيش فاتورة ولا استحقاق مقابله."
                ),
                expected=_round(amount),
                actual=Decimal("0.00"),
                difference=_round(amount),
            )
        )

    for accrual in accruals:
        amount = _money(accrual.amount, field="accrual.amount")
        if accrual.reversed_in is None:
            unreversed_total += abs(amount)
            findings.append(
                AccrualFinding(
                    reference=accrual.reference,
                    account=accrual.account,
                    period=accrual.period,
                    rule_id="ACCRUAL_NOT_REVERSED",
                    severity="تحذير",
                    title_ar="استحقاق ما اتعكسش",
                    detail_ar=(
                        f"الاستحقاق {accrual.reference} على {accrual.account} "
                        f"لشهر {accrual.period} بمبلغ {_round(amount)} "
                        f"ولسه مفتوح في {next_period(accrual.period)}."
                    ),
                    expected=_round(amount),
                    actual=Decimal("0.00"),
                    difference=_round(amount),
                )
            )
            continue
        # A reversal recorded without its own amount is the normal full reversal of the
        # accrual; only a recorded amount can disagree with the accrual.
        reversed_amount = (
            amount
            if accrual.reversed_amount is None
            else _money(accrual.reversed_amount, field="accrual.reversed_amount")
        )
        difference = _round(reversed_amount - amount)
        if abs(difference) > tolerance:
            mismatch_total += abs(difference)
            findings.append(
                AccrualFinding(
                    reference=accrual.reference,
                    account=accrual.account,
                    period=accrual.period,
                    rule_id="ACCRUAL_REVERSAL_MISMATCH",
                    severity="تحذير",
                    title_ar="عكس الاستحقاق بمبلغ مختلف",
                    detail_ar=(
                        f"الاستحقاق {accrual.reference}: المبلغ {_round(amount)} "
                        f"واللي اتعكس {_round(reversed_amount)} بفرق {difference}."
                    ),
                    expected=_round(amount),
                    actual=_round(reversed_amount),
                    difference=difference,
                )
            )

    return AccrualReport(
        findings=tuple(findings),
        expenses_checked=len(expenses),
        accruals_checked=len(accruals),
        missing_total=_round(missing_total),
        unreversed_total=_round(unreversed_total),
        mismatch_total=_round(mismatch_total),
    )
