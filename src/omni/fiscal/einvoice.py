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

from omni.fiscal.money import ZERO, as_decimal
from omni.fiscal.settings import MoneySettings
from omni.rules.checksums import egypt_trn_check

__all__ = [
    "SCHEMA_NOTE_AR",
    "SCHEMA_VERIFIED",
    "InvoiceIssue",
    "InvoiceReport",
    "validate_invoice",
]

REQUIRED = ("invoice_number", "issue_date", "seller_trn", "buyer_trn", "lines")
ONE = Decimal("1")

# The official e-invoice schema is served by the ETA from an authenticated
# endpoint (`GET /api/v1.0/documenttypes/{id}/versions/{vid}`), not as a file we
# can store and check against. Until it is obtained through that authority, this
# validator proves the required fields and the invoice's own arithmetic, and the
# flag stays false so no reader mistakes a clean report for schema conformance.
SCHEMA_VERIFIED = False
SCHEMA_NOTE_AR = (
    "لم يُتحقق: مخطط الفاتورة الإلكترونية الرسمي لم يُنزَّل بعد، فالفحص هنا على الحقول "
    "والحساب فقط وليس مطابقة للمخطط. المخطط يُقبل من مصلحة الضرائب المصرية وحدها "
    "(https://sdk.invoicing.eta.gov.eg/)."
)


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
    vat_by_rate: Mapping[str, Decimal] | None = None
    schema_verified: bool = SCHEMA_VERIFIED
    schema_note_ar: str = SCHEMA_NOTE_AR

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
            "schema_verified": self.schema_verified,
            "schema_note_ar": self.schema_note_ar,
            "vat_by_rate": {
                rate: str(value) for rate, value in sorted((self.vat_by_rate or {}).items())
            },
        }


def validate_invoice(  # noqa: PLR0912 - one branch per declared refusal
    invoice: Mapping[str, Any],
    *,
    vat_rate: str | Decimal,
    settings: MoneySettings | None = None,
) -> InvoiceReport:
    """Validate one invoice against the required fields and its own arithmetic.

    ``vat_rate`` is the invoice's default rate. A line may carry its own ``rate``
    and that one wins, because an Egyptian invoice legally mixes rates: an export
    line at zero, machinery at five per cent, the standard rate on the rest. One
    rate for the whole invoice would charge the export line at the standard rate
    and then report the difference as a total mismatch, which is a discrepancy
    the filer never made.

    The recomputed total is the sum of line nets plus each line's tax at its own
    rate; a declared total that differs is reported as a mismatch with the exact
    difference. Rounding is the project's declared law, not a fixed one.
    """
    cfg = settings or MoneySettings()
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
    vat_by_rate: dict[str, Decimal] = {}
    lines = invoice.get("lines") or ()
    for index, line in enumerate(lines):
        line_net = as_decimal(line.get("net"), field=f"lines[{index}].net")
        if line_net < ZERO:
            issues.append(InvoiceIssue(f"lines[{index}]", "negative_net", "قيمة السطر سالبة"))
        line_rate = rate
        if line.get("rate") is not None:
            line_rate = as_decimal(line["rate"], field=f"lines[{index}].rate")
            if not (ZERO <= line_rate <= ONE):
                issues.append(
                    InvoiceIssue(
                        f"lines[{index}]",
                        "bad_rate",
                        f"نسبة السطر {line_rate} خارج المدى من 0 إلى 1",
                    )
                )
                line_rate = ZERO
        line_vat = cfg.round(line_net * line_rate)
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
        key = str(line_rate)
        vat_by_rate[key] = vat_by_rate.get(key, ZERO) + line_vat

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
        vat_by_rate=vat_by_rate,
    )


def validate_many(
    invoices: Sequence[Mapping[str, Any]],
    *,
    vat_rate: str | Decimal,
    settings: MoneySettings | None = None,
) -> dict[str, Any]:
    """Validate a batch and count the invoices that failed."""
    reports = [validate_invoice(item, vat_rate=vat_rate, settings=settings) for item in invoices]
    return {
        "invoices": [report.to_dict() for report in reports],
        "count": len(reports),
        "invalid": sum(1 for report in reports if not report.is_valid),
        "schema_verified": SCHEMA_VERIFIED,
        "schema_note_ar": SCHEMA_NOTE_AR,
    }
