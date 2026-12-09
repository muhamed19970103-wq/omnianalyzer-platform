"""E-invoice validation: required fields, totals, and the shape of the tax number.

The validator proves what it can prove and says what it cannot. The Egyptian
tax registration number carries no check digit, so a nine-digit number that
passes is reported as shape-valid only, and the reason says so instead of
implying the number belongs to the seller.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any

from omni.fiscal.money import ZERO, as_decimal, round_by_law
from omni.rules.checksums import egypt_trn_check

__all__ = ["InvoiceIssue", "InvoiceReport", "validate_invoice"]

REQUIRED = ("invoice_number", "issue_date", "seller_trn", "buyer_trn", "lines")


@dataclass(frozen=True)
class InvoiceIssue:
    """One problem found in an invoice."""

    field: str
    code: str
    message_ar: str

    def to_dict(self) -> dict[str, Any]:
        """Canonical, JSON-safe form."""
        return {"field": self.field, "code": self.code, "message_ar": self.message_ar}


@dataclass(frozen=True)
class InvoiceReport:
    """The verdict on one invoice."""

    invoice_number: str
    issues: tuple[InvoiceIssue, ...]
    net: Decimal
    vat: Decimal
    total: Decimal
    declared_total: Decimal | None
    trn_note_ar: str

    @property
    def is_valid(self) -> bool:
        """True only when no issue was found."""
        return not self.issues

    def to_dict(self) -> dict[str, Any]:
        """Canonical, JSON-safe form."""
        return {
            "invoice_number": self.invoice_number,
            "is_valid": self.is_valid,
            "issues": [item.to_dict() for item in self.issues],
            "issue_count": len(self.issues),
            "net": str(self.net),
            "vat": str(self.vat),
            "total": str(self.total),
            "declared_total": str(self.declared_total) if self.declared_total is not None else None,
            "trn_note_ar": self.trn_note_ar,
        }


def validate_invoice(  # noqa: PLR0912 - one branch per declared refusal
    invoice: Mapping[str, Any], *, vat_rate: str | Decimal
) -> InvoiceReport:
    """Validate one invoice against the required fields and its own arithmetic.

    The recomputed total is the sum of line nets plus each line's tax at the
    given rate; a declared total that differs by more than a piastre is
    reported as a mismatch with the exact difference.
    """
    issues: list[InvoiceIssue] = []
    for field in REQUIRED:
        if not invoice.get(field):
            issues.append(InvoiceIssue(field, "missing", f"الحقل {field} مطلوب"))

    number = str(invoice.get("invoice_number") or "")
    raw_date = invoice.get("issue_date")
    if raw_date:
        try:
            date.fromisoformat(str(raw_date))
        except ValueError:
            issues.append(
                InvoiceIssue("issue_date", "bad_date", "تاريخ الفاتورة ليس بصيغة YYYY-MM-DD")
            )

    trn_note = ""
    for role in ("seller_trn", "buyer_trn"):
        value = str(invoice.get(role) or "")
        if not value:
            continue
        check = egypt_trn_check(value)
        if not check.ok:
            issues.append(
                InvoiceIssue(role, "bad_trn", f"الرقم الضريبي غير صحيح الشكل: {check.reason}")
            )
        else:
            trn_note = f"الرقم الضريبي صحيح الشكل فقط: {check.reason}"

    rate = as_decimal(vat_rate, field="vat_rate")
    net = ZERO
    vat = ZERO
    lines = invoice.get("lines") or ()
    for index, line in enumerate(lines):
        line_net = as_decimal(line.get("net"), field=f"lines[{index}].net")
        if line_net < ZERO:
            issues.append(InvoiceIssue(f"lines[{index}]", "negative_net", "قيمة السطر سالبة"))
        line_vat = round_by_law(line_net * rate, "half_up")
        if line.get("vat") is not None:
            declared = as_decimal(line["vat"], field=f"lines[{index}].vat")
            if declared != line_vat:
                issues.append(
                    InvoiceIssue(
                        f"lines[{index}]",
                        "line_vat_mismatch",
                        f"ضريبة السطر محسوبة {line_vat} والمعلنة {declared}",
                    )
                )
        net += line_net
        vat += line_vat

    total = net + vat
    declared_total = (
        as_decimal(invoice["total"], field="total") if invoice.get("total") is not None else None
    )
    if declared_total is not None and declared_total != total:
        issues.append(
            InvoiceIssue(
                "total",
                "total_mismatch",
                f"الإجمالي المعلن {declared_total} والمحسوب {total} بفرق {declared_total - total}",
            )
        )

    return InvoiceReport(
        invoice_number=number,
        issues=tuple(issues),
        net=net,
        vat=vat,
        total=total,
        declared_total=declared_total,
        trn_note_ar=trn_note,
    )


def validate_many(
    invoices: Sequence[Mapping[str, Any]], *, vat_rate: str | Decimal
) -> dict[str, Any]:
    """Validate a batch and count the invoices that failed."""
    reports = [validate_invoice(item, vat_rate=vat_rate) for item in invoices]
    return {
        "invoices": [report.to_dict() for report in reports],
        "count": len(reports),
        "invalid": sum(1 for report in reports if not report.is_valid),
    }
