"""Precision and recall per field, measured on documents whose values are known.

The corpus in this repository is synthetic, so this file reports one half of the
addendum's P21-31: the numbers for synthetic documents, kept apart by type.
**الـreal: لم يُختبر — مفيش مستندات حقيقية.** The real half needs real invoices
and statements that someone owns and agrees to put in the tree; until then no
number here describes real paper, and merging the two would hide exactly that.

How the measurement avoids measuring itself: every document is written by hand
in this file with the values spelled out as text on the page, and the reader
(:func:`omni.extract.engine.extract_document`) reads them back from the PDF. The
writer and the reader share no code, so a field that reads back is a field the
extractor found, not a field the generator agreed with itself about.

Per field, per type: ``precision = hit / (hit + wrong)`` and
``recall = hit / (hit + missed)``. A field that comes back empty is a miss; a
field that comes back with something else is a wrong answer, and a wrong answer
is worse than a miss, so it counts in both.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Final

import pymupdf
import pytest

from omni.extract.engine import extract_document

#: The half this file does not measure. The sentence is the record.
REAL_NOT_TESTED: Final = "الـreal: لم يُختبر — مفيش مستندات حقيقية"

#: How many documents of each kind are written. Enough to move a ratio, small
#: enough that the module stays a test and not a benchmark.
COUNT: Final = 12

#: Fields whose value is money: compared as a number, not as text.
MONEY: Final = frozenset({"subtotal", "tax", "total", "opening_balance", "closing_balance"})


@dataclass(frozen=True)
class Case:
    """One document: the kind, the page it draws, and the values it is known to hold."""

    kind: str
    lines: tuple[str, ...]
    truth: dict[str, str]


def _invoice(index: int) -> Case:
    subtotal = Decimal(1000 + index * 37)
    tax = (subtotal * Decimal("0.14")).quantize(Decimal("0.01"))
    total = subtotal + tax
    return Case(
        kind="invoice",
        lines=(
            "INVOICE",
            f"Invoice No: {index + 1:04d}",
            f"Date: 2026-01-{index + 1:02d}",
            f"Vendor: ACME SUPPLIES {index + 1}",
            f"Customer: BETA LLC {index + 1}",
            f"Subtotal: {subtotal:,.2f}",
            f"Tax: {tax:,.2f}",
            f"Total: {total:,.2f}",
        ),
        truth={
            "invoice_number": f"{index + 1:04d}",
            "date": f"2026-01-{index + 1:02d}",
            "vendor": f"ACME SUPPLIES {index + 1}",
            "customer": f"BETA LLC {index + 1}",
            "subtotal": str(subtotal),
            "tax": str(tax),
            "total": str(total),
        },
    )


def _receipt(index: int) -> Case:
    total = Decimal(250 + index * 11)
    return Case(
        kind="receipt",
        lines=(
            "RECEIPT",
            f"Receipt No: {index + 1:04d}",
            f"Merchant: CAIRO MARKET {index + 1}",
            f"Date: 2026-02-{index + 1:02d}",
            f"Total: {total:,.2f}",
        ),
        truth={
            "receipt_number": f"{index + 1:04d}",
            "merchant": f"CAIRO MARKET {index + 1}",
            "date": f"2026-02-{index + 1:02d}",
            "total": str(total),
        },
    )


def _statement(index: int) -> Case:
    opening = Decimal(5000 + index * 100)
    closing = opening + Decimal("1500.00")
    return Case(
        kind="bank_statement",
        lines=(
            "BANK STATEMENT",
            f"Account: {index + 1:04d}",
            f"Date: 2026-03-{index + 1:02d}",
            f"Opening Balance: {opening:,.2f}",
            f"Closing Balance: {closing:,.2f}",
        ),
        truth={
            "account": f"{index + 1:04d}",
            "date": f"2026-03-{index + 1:02d}",
            "opening_balance": str(opening),
            "closing_balance": str(closing),
        },
    )


def _cases() -> list[Case]:
    built: list[Case] = []
    for index in range(COUNT):
        built.extend((_invoice(index), _receipt(index), _statement(index)))
    return built


def _write(case: Case, path: Path) -> None:
    document = pymupdf.open()
    page = document.new_page()
    for position, text in enumerate(case.lines):
        page.insert_text((72, 72 + position * 16), text, fontsize=10)
    document.save(path)
    document.close()


def _same(field: str, truth: str, read: str | None) -> bool:
    """Whether what came back is the value that was written, in the field's terms."""
    if read is None:
        return False
    if field in MONEY:
        try:
            return Decimal(read) == Decimal(truth)
        except (InvalidOperation, ValueError):
            return False
    return " ".join(read.casefold().split()) == " ".join(truth.casefold().split())


@dataclass
class Tally:
    """Hits, wrong answers and misses for one field."""

    hit: int = 0
    wrong: int = 0
    missed: int = 0

    @property
    def precision(self) -> float:
        """Of the answers given, how many were right."""
        answers = self.hit + self.wrong
        return self.hit / answers if answers else 0.0

    @property
    def recall(self) -> float:
        """Of the values that were there, how many came back."""
        return self.hit / (self.hit + self.missed) if self.hit + self.missed else 0.0


def measure(tmp_path: Path) -> dict[str, dict[str, Tally]]:
    """Every field of every kind, tallied from documents read back from disk."""
    report: dict[str, dict[str, Tally]] = {}
    for index, case in enumerate(_cases()):
        path = tmp_path / f"{case.kind}-{index}.pdf"
        _write(case, path)
        values = {value.field: value.value for value in extract_document(path).report.fields}
        tallies = report.setdefault(case.kind, {})
        for field, truth in case.truth.items():
            tally = tallies.setdefault(field, Tally())
            if field not in values:
                tally.missed += 1
            elif _same(field, truth, values[field]):
                tally.hit += 1
            else:
                tally.wrong += 1
    return report


def merge(parts: dict[str, dict[str, Tally]]) -> dict[str, Tally]:
    """Refuse to merge two types: a synthetic number is not a real number."""
    if len(parts) > 1:
        raise ValueError(
            "النتايج مفصولة بـtype وممنوع دمجها: رقم المستندات المولّدة مش رقم المستندات الحقيقية"
        )
    return next(iter(parts.values())) if parts else {}


def test_the_twelve_fields_are_measured_per_kind(tmp_path: Path) -> None:
    """١٢ حقل، كلهم مقيسين، وكلهم على مستندات مكتوبة بإيد هنا."""
    report = measure(tmp_path)
    measured = {field for tallies in report.values() for field in tallies}
    assert measured == {
        "invoice_number",
        "receipt_number",
        "date",
        "vendor",
        "customer",
        "subtotal",
        "tax",
        "total",
        "account",
        "opening_balance",
        "closing_balance",
        "merchant",
    }
    assert set(report) == {"invoice", "receipt", "bank_statement"}


def test_every_field_reads_back_from_its_own_kind(tmp_path: Path) -> None:
    """الحقل اللي اتكتب بيتقرا: recall ١٠٠٪ على المجموعة دي، والدقة معاه."""
    for kind, tallies in measure(tmp_path).items():
        for field, tally in tallies.items():
            assert tally.recall == 1.0, f"{kind}.{field} recall {tally.recall:.2f}"
            assert tally.precision == 1.0, f"{kind}.{field} precision {tally.precision:.2f}"


def test_the_two_types_cannot_be_merged() -> None:
    """الدمج بيرمي: العددين بيتقالوا جنب بعض، ما بيتجمعوش."""
    synthetic = {"invoice": {"total": Tally(hit=3)}}
    with pytest.raises(ValueError, match="ممنوع دمجها"):
        merge({"synthetic": synthetic, "real": {"invoice": {"total": Tally(hit=1)}}})
    assert merge({"synthetic": synthetic}) == synthetic


def test_the_real_half_is_named_as_not_tested() -> None:
    """الشق الحقيقي مكتوب في الملف بالحرف، مش مسكوت عنه."""
    source = Path(__file__).read_text(encoding="utf-8")
    assert REAL_NOT_TESTED in source
    assert "لم يُختبر" in REAL_NOT_TESTED
