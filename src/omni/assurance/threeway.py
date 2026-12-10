"""Three-way match: purchase order, goods receipt and invoice.

The match runs line by line on the purchase order. An invoice line with no receipt
is a payment for goods nobody recorded receiving; a receipt with no invoice is an
unrecorded liability; a price or quantity outside tolerance is a difference the
auditor has to explain. Every exception carries its numbers, not a verdict.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any

#: A price difference up to this share of the ordered price is rounding.
DEFAULT_PRICE_TOLERANCE = Decimal("0.01")
#: Received quantity may exceed the ordered quantity by this share.
DEFAULT_QUANTITY_TOLERANCE = Decimal("0.02")
_ONE = Decimal("1")


@dataclass(frozen=True, slots=True)
class PoLine:
    """An ordered line."""

    po: str
    item: str
    quantity: Decimal
    unit_price: Decimal


@dataclass(frozen=True, slots=True)
class ReceiptLine:
    """A received line against a purchase order."""

    po: str
    item: str
    quantity: Decimal


@dataclass(frozen=True, slots=True)
class InvoiceLine:
    """An invoiced line, with the document it came from."""

    po: str
    item: str
    quantity: Decimal
    unit_price: Decimal
    document: str = ""


@dataclass(frozen=True, slots=True)
class Mismatch:
    """One disagreement, named with the three sides that disagree."""

    code: str
    po: str
    item: str
    reason: str

    def to_dict(self) -> dict[str, str]:
        """A JSON-ready view."""
        return {"code": self.code, "po": self.po, "item": self.item, "reason": self.reason}


@dataclass(frozen=True, slots=True)
class MatchReport:
    """What matched and what did not."""

    matched: int = 0
    exceptions: tuple[Mismatch, ...] = field(default_factory=tuple)

    def by_code(self) -> dict[str, int]:
        """How many exceptions of each kind."""
        counts: dict[str, int] = {}
        for item in self.exceptions:
            counts[item.code] = counts.get(item.code, 0) + 1
        return counts

    def to_dict(self) -> dict[str, Any]:
        """A JSON-ready view."""
        return {
            "matched": self.matched,
            "counts": self.by_code(),
            "exceptions": [item.to_dict() for item in self.exceptions],
        }


def _key(po: str, item: str) -> tuple[str, str]:
    return (str(po), str(item))


def _decimal(value: Any) -> Decimal:
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        return Decimal("0")


def _prices_text(prices: set[Decimal]) -> str:
    """The ordered prices as one readable phrase."""
    return " or ".join(str(price) for price in sorted(prices))


def _receipt_side(
    po: str, item: str, ordered: Decimal, received: Decimal, tolerance: Decimal
) -> list[Mismatch]:
    """What the goods receipt disagrees with, if anything.

    ``ordered`` is every line of this item on the order added up, because one item
    is often ordered twice on the same purchase order, at two prices or for two
    delivery dates. Comparing the receipt with only the last of those lines
    reported a correct delivery as an over-receipt.
    """
    if received == 0:
        return [
            Mismatch("no_receipt", po, item, f"no goods receipt for an order of {ordered}"),
        ]
    if received > ordered * (_ONE + tolerance):
        return [
            Mismatch("over_receipt", po, item, f"received {received} against {ordered} ordered"),
        ]
    return []


def _invoice_side(
    po: str,
    item: str,
    prices: set[Decimal],
    lines: list[InvoiceLine],
    *,
    received: Decimal,
    tolerance: Decimal,
) -> list[Mismatch]:
    """What the invoice disagrees with, if anything."""
    if not lines:
        if received:
            return [Mismatch("no_invoice", po, item, f"received {received} and never invoiced")]
        return []
    out: list[Mismatch] = []
    invoiced = sum((_decimal(line.quantity) for line in lines), Decimal("0"))
    if received and invoiced > received:
        out.append(
            Mismatch("over_invoiced", po, item, f"invoiced {invoiced} against {received} received")
        )
    for line in lines:
        price = _decimal(line.unit_price)
        # The item may be ordered at more than one price on the same order, so a
        # line is wrong only when its price matches none of them.
        if any(abs(price - ordered) <= ordered * tolerance for ordered in prices):
            continue
        out.append(
            Mismatch(
                "price_mismatch",
                po,
                item,
                f"invoice {line.document or '(no document)'} prices at {price} "
                f"against {_prices_text(prices)} ordered",
            )
        )
    return out


def match(
    orders: list[PoLine],
    receipts: list[ReceiptLine],
    invoices: list[InvoiceLine],
    *,
    price_tolerance: Decimal = DEFAULT_PRICE_TOLERANCE,
    quantity_tolerance: Decimal = DEFAULT_QUANTITY_TOLERANCE,
) -> MatchReport:
    """Match the three documents on the purchase-order line."""
    ordered: dict[tuple[str, str], list[PoLine]] = {}
    for line in orders:
        ordered.setdefault(_key(line.po, line.item), []).append(line)
    received: dict[tuple[str, str], Decimal] = {}
    for receipt in receipts:
        key = _key(receipt.po, receipt.item)
        received[key] = received.get(key, Decimal("0")) + _decimal(receipt.quantity)
    invoiced: dict[tuple[str, str], list[InvoiceLine]] = {}
    for invoice in invoices:
        invoiced.setdefault(_key(invoice.po, invoice.item), []).append(invoice)

    found: list[Mismatch] = []
    matched = 0
    for key, order_lines in ordered.items():
        po, item = key
        quantity_ordered = sum((line.quantity for line in order_lines), Decimal("0"))
        prices = {line.unit_price for line in order_lines}
        quantity_in = received.get(key, Decimal("0"))
        lines = invoiced.get(key, [])
        before = len(found)
        found += _receipt_side(po, item, quantity_ordered, quantity_in, quantity_tolerance)
        found += _invoice_side(
            po, item, prices, lines, received=quantity_in, tolerance=price_tolerance
        )
        if len(found) == before:
            matched += len(order_lines)
    for key, lines in invoiced.items():
        if key in ordered:
            continue
        for line in lines:
            found.append(
                Mismatch(
                    "no_order",
                    line.po,
                    line.item,
                    f"invoice {line.document or '(no document)'} for a line that was never ordered",
                )
            )
    return MatchReport(matched=matched, exceptions=tuple(found))
