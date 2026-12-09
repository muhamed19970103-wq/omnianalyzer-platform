"""Arithmetic validation for money documents: the sums that must close.

An invoice that does not add up is a misread, a discount nobody wrote down, or
fraud. The platform's job is to say which one it cannot rule out, with the two
numbers and the difference, and never to adjust a value to make the document
balance: a silently corrected total is a document that no longer matches its
source.

Every number here is a :class:`~decimal.Decimal`. A ``float`` is refused at the
door, because a float total that "closes" at two places can be off by a piastre
in the ledger, and the whole point of the check is the piastre.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Final

from omni.validation.findings import Finding, ValidationReport, finding, report

#: One piastre: the smallest amount a difference may be and still be a rounding
#: artefact of a legal two-decimal currency. A caller with a three-decimal
#: currency passes its own tolerance.
DEFAULT_TOLERANCE: Final[Decimal] = Decimal("0.01")


class MoneyPathError(TypeError):
    """Raised when a binary float reaches a money calculation."""


def as_decimal(value: Any, *, field_name: str = "value") -> Decimal:
    """Read one amount as a Decimal, refusing a float instead of rounding it."""
    if isinstance(value, bool):
        raise MoneyPathError(f"{field_name} is a bool, not an amount")
    if isinstance(value, float):
        raise MoneyPathError(
            f"{field_name} is a float ({value!r}); money arithmetic is Decimal only"
        )
    if isinstance(value, Decimal):
        return value
    if isinstance(value, int):
        return Decimal(value)
    if isinstance(value, str):
        try:
            return Decimal(value.strip())
        except Exception as exc:  # the message names the field, which the cause does not
            raise MoneyPathError(f"{field_name} is not a decimal string: {value!r}") from exc
    raise MoneyPathError(f"{field_name} is {type(value).__name__}, not an amount")


def _difference(actual: Decimal, expected: Decimal) -> Decimal:
    return actual - expected


def _within(actual: Decimal, expected: Decimal, tolerance: Decimal) -> bool:
    return abs(_difference(actual, expected)) <= tolerance


@dataclass(frozen=True, slots=True)
class LineItem:
    """One invoice line: what was bought, how much of it, and at what price."""

    index: int
    quantity: Decimal
    unit_price: Decimal
    line_total: Decimal
    description: str = ""

    def computed_total(self) -> Decimal:
        """The line total the quantity and the price imply, exactly."""
        return self.quantity * self.unit_price

    def to_dict(self) -> dict[str, Any]:
        """Serialise for the report."""
        return {
            "index": self.index,
            "description": self.description,
            "quantity": str(self.quantity),
            "unit_price": str(self.unit_price),
            "line_total": str(self.line_total),
            "computed_total": str(self.computed_total()),
        }


def check_line_totals(
    items: Iterable[LineItem], *, tolerance: Decimal = DEFAULT_TOLERANCE
) -> list[Finding]:
    """Every line's quantity times its price must equal the line total."""
    found: list[Finding] = []
    for item in items:
        as_decimal(item.quantity, field_name=f"line {item.index} quantity")
        as_decimal(item.unit_price, field_name=f"line {item.index} price")
        as_decimal(item.line_total, field_name=f"line {item.index} total")
        computed = item.computed_total()
        if _within(item.line_total, computed, tolerance):
            continue
        found.append(
            finding(
                "OMNI-VAL-031",
                subject=f"line {item.index}",
                line=item.index,
                quantity=item.quantity,
                price=item.unit_price,
                computed=computed,
                written=item.line_total,
                difference=_difference(item.line_total, computed),
            )
        )
    return found


def check_lines_sum(
    items: Iterable[LineItem],
    subtotal: Decimal,
    *,
    tolerance: Decimal = DEFAULT_TOLERANCE,
) -> list[Finding]:
    """The lines must add up to the subtotal the document states."""
    subtotal = as_decimal(subtotal, field_name="subtotal")
    total = sum(
        (as_decimal(item.line_total, field_name="line total") for item in items), Decimal(0)
    )
    if _within(total, subtotal, tolerance):
        return []
    return [
        finding(
            "OMNI-VAL-030",
            subject="subtotal",
            actual=total,
            expected=subtotal,
            difference=_difference(total, subtotal),
        )
    ]


def check_tax(
    base: Decimal,
    rate: Decimal,
    tax: Decimal,
    *,
    tolerance: Decimal = DEFAULT_TOLERANCE,
    subject: str = "tax",
) -> list[Finding]:
    """The tax must equal the base times the rate, with the rate as a fraction."""
    base = as_decimal(base, field_name="tax base")
    rate = as_decimal(rate, field_name="tax rate")
    tax = as_decimal(tax, field_name="tax")
    if rate < 0 or rate > 1:
        return [finding("OMNI-VAL-036", subject=subject, rate=rate)]
    expected = (base * rate).quantize(Decimal("0.01"))
    if _within(tax, expected, tolerance):
        return []
    return [
        finding(
            "OMNI-VAL-032",
            subject=subject,
            actual=tax,
            base=base,
            rate=rate,
            expected=expected,
        )
    ]


def check_net_plus_tax(
    net: Decimal,
    tax: Decimal,
    total: Decimal,
    *,
    tolerance: Decimal = DEFAULT_TOLERANCE,
    subject: str = "total",
) -> list[Finding]:
    """The net plus the tax must equal the total."""
    net = as_decimal(net, field_name="net")
    tax = as_decimal(tax, field_name="tax")
    total = as_decimal(total, field_name="total")
    computed = net + tax
    if _within(total, computed, tolerance):
        return []
    return [
        finding(
            "OMNI-VAL-033",
            subject=subject,
            net=net,
            tax=tax,
            computed=computed,
            total=total,
        )
    ]


def check_cross_foot(
    columns: Mapping[str, Decimal],
    total: Decimal,
    *,
    tolerance: Decimal = DEFAULT_TOLERANCE,
    subject: str = "grand total",
) -> list[Finding]:
    """The column totals of a statement must add up to its grand total."""
    total = as_decimal(total, field_name="grand total")
    computed = sum(
        (as_decimal(value, field_name=name) for name, value in columns.items()), Decimal(0)
    )
    if _within(computed, total, tolerance):
        return []
    return [
        finding(
            "OMNI-VAL-034",
            subject=subject,
            actual=computed,
            expected=total,
            difference=_difference(computed, total),
            columns=", ".join(sorted(columns)),
        )
    ]


def check_no_floats(values: Mapping[str, Any], *, subject: str = "row") -> list[Finding]:
    """Report every float that reached a money column, instead of quietly rounding it."""
    found: list[Finding] = []
    for field_name, value in values.items():
        if isinstance(value, float):
            found.append(
                finding(
                    "OMNI-VAL-035",
                    subject=f"{subject}.{field_name}",
                    detail=f"{field_name}={value!r}",
                )
            )
    return found


def validate_invoice_math(
    *,
    subtotal: Decimal | None = None,
    tax: Decimal | None = None,
    tax_rate: Decimal | None = None,
    total: Decimal | None = None,
    items: Iterable[LineItem] = (),
    tolerance: Decimal = DEFAULT_TOLERANCE,
    subject: str = "invoice",
) -> ValidationReport:
    """Run every arithmetic check the document gives the numbers for.

    A check runs only when its inputs are present: an invoice with no tax line is
    not an invoice with a zero tax line, and inventing a zero would create a
    finding out of a missing field.
    """
    lines = list(items)
    found: list[Finding] = []
    found.extend(check_line_totals(lines, tolerance=tolerance))
    if subtotal is not None and lines:
        found.extend(check_lines_sum(lines, subtotal, tolerance=tolerance))
    if tax is not None and tax_rate is not None and subtotal is not None:
        found.extend(check_tax(subtotal, tax_rate, tax, tolerance=tolerance))
    if subtotal is not None and tax is not None and total is not None:
        found.extend(check_net_plus_tax(subtotal, tax, total, tolerance=tolerance))
    return report(subject, *found)
