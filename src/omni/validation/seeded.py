"""Seeded errors, and the measured rate at which the checks catch them.

A validator that is only tested on the happy path is a claim, not a measurement.
This module builds the measurement: it takes a clean table, plants one known
defect of a known kind in it, and asks the real checks whether they caught it -
the import gate for the shape of the file, the arithmetic for the figures.

Two rules keep the number honest:

* a seed counts as caught only when the *expected* code fires, not when any
  finding happens to appear; a check that fires for the wrong reason has not
  caught the defect;
* a seed that is missed is listed with the row and the code that should have
  fired, so the rate can never be read without the misses that produced it.

The rate is data, not a slogan: :meth:`DetectionReport.as_dict` is what a report
quotes, and the test asserts the number the run actually produced.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Final

from omni.validation.arithmetic import LineItem, validate_invoice_math
from omni.validation.findings import Finding
from omni.validation.imports import inspect_table

#: The clean table every seed starts from: money, quantity, price, total, date.
CLEAN_HEADERS: Final[tuple[str, ...]] = (
    "المنتج",
    "الكمية",
    "السعر",
    "الإجمالي",
    "المبلغ",
    "التاريخ",
)

CLEAN_ROWS: Final[tuple[tuple[Any, ...], ...]] = (
    ("ورق", "3", "40.00", "120.00", "120.00", "2026-01-02"),
    ("حبر", "1", "80.00", "80.00", "80.00", "2026-01-03"),
    ("دباسة", "2", "15.50", "31.00", "31.00", "2026-01-04"),
)


@dataclass(frozen=True, slots=True)
class Seed:
    """One planted defect: what was broken, and the code that must catch it."""

    kind: str
    code: str
    note_ar: str
    headers: tuple[Any, ...]
    rows: tuple[tuple[Any, ...], ...]
    delimiter: str | None = None

    def caught_by(self, findings: Iterable[Finding]) -> bool:
        """True only when the expected code fired, whatever else did."""
        return any(item.code == self.code for item in findings)


def _with_cell(row: int, column: int, value: Any) -> tuple[tuple[Any, ...], ...]:
    rows = [list(item) for item in CLEAN_ROWS]
    rows[row][column] = value
    return tuple(tuple(item) for item in rows)


def _seeds() -> list[Seed]:
    """Every defect this suite plants, one per check the gate claims."""
    blank_column = [list(item) for item in CLEAN_ROWS]
    for row in blank_column:
        row[5] = ""
    duplicate_header = (*CLEAN_HEADERS[:-1], "المبلغ")
    unnamed_header = (*CLEAN_HEADERS[:1], "", *CLEAN_HEADERS[2:])
    numeric_headers: tuple[Any, ...] = ("100", "200", "300", "400", "500", "600")
    broken_encoding = _with_cell(1, 0, "حبر\ufffd")
    return [
        Seed(
            kind="money_text",
            code="OMNI-VAL-065",
            note_ar="خلية في عمود المبلغ نص مش رقم",
            headers=CLEAN_HEADERS,
            rows=_with_cell(1, 4, "غير معروف"),
        ),
        Seed(
            kind="date_junk",
            code="OMNI-VAL-066",
            note_ar="تاريخ مش مقروء في عمود التاريخ",
            headers=CLEAN_HEADERS,
            rows=_with_cell(1, 5, "مش تاريخ خالص"),
        ),
        Seed(
            kind="duplicate_row",
            code="OMNI-VAL-068",
            note_ar="صف مكرر بالحرف",
            headers=CLEAN_HEADERS,
            rows=(*CLEAN_ROWS, CLEAN_ROWS[0]),
        ),
        Seed(
            kind="empty_column",
            code="OMNI-VAL-067",
            note_ar="عمود فاضي بالكامل",
            headers=CLEAN_HEADERS,
            rows=tuple(tuple(item) for item in blank_column),
        ),
        Seed(
            kind="duplicate_header",
            code="OMNI-VAL-062",
            note_ar="اسم عمود مكرر",
            headers=duplicate_header,
            rows=CLEAN_ROWS,
        ),
        Seed(
            kind="unnamed_header",
            code="OMNI-VAL-063",
            note_ar="عمود بلا اسم",
            headers=unnamed_header,
            rows=CLEAN_ROWS,
        ),
        Seed(
            kind="header_is_data",
            code="OMNI-VAL-064",
            note_ar="الصف الأول بيانات مش عناوين",
            headers=numeric_headers,
            rows=CLEAN_ROWS,
        ),
        Seed(
            kind="broken_encoding",
            code="OMNI-VAL-069",
            note_ar="حرف بديل من ترميز غلط",
            headers=CLEAN_HEADERS,
            rows=broken_encoding,
        ),
        Seed(
            kind="wrong_delimiter",
            code="OMNI-VAL-061",
            note_ar="الفاصل جوّه القيمة فطلع عمود واحد",
            headers=("المنتج;الكمية;المبلغ",),
            rows=(("ورق;3;120.00",), ("حبر;1;80.00",)),
            delimiter=",",
        ),
        Seed(
            kind="empty_file",
            code="OMNI-VAL-060",
            note_ar="ملف بعناوين وبلا صفوف",
            headers=CLEAN_HEADERS,
            rows=(),
        ),
    ]


def gate_seeds() -> list[Seed]:
    """The seeds the import gate is expected to catch."""
    return _seeds()


@dataclass(frozen=True, slots=True)
class Outcome:
    """What happened to one seed."""

    kind: str
    code: str
    caught: bool
    fired: tuple[str, ...] = ()
    note_ar: str = ""

    def to_dict(self) -> dict[str, Any]:
        """Plain data for the report."""
        return {
            "kind": self.kind,
            "expected_code": self.code,
            "caught": self.caught,
            "fired": list(self.fired),
            "note_ar": self.note_ar,
        }


@dataclass(frozen=True, slots=True)
class DetectionReport:
    """The measured rate, per kind and overall, with the misses kept visible."""

    outcomes: tuple[Outcome, ...] = ()

    @property
    def total(self) -> int:
        """How many seeds were planted."""
        return len(self.outcomes)

    @property
    def caught(self) -> int:
        """How many were caught by the code that was supposed to catch them."""
        return sum(1 for item in self.outcomes if item.caught)

    @property
    def missed(self) -> tuple[Outcome, ...]:
        """The seeds no check caught, in the order they were planted."""
        return tuple(item for item in self.outcomes if not item.caught)

    @property
    def rate(self) -> float:
        """Caught over planted; ``0.0`` when nothing was planted, never a guess."""
        return self.caught / self.total if self.total else 0.0

    def per_kind(self) -> dict[str, float]:
        """The rate for each kind of defect, one entry per kind."""
        kinds: dict[str, list[bool]] = {}
        for item in self.outcomes:
            kinds.setdefault(item.kind, []).append(item.caught)
        return {kind: sum(values) / len(values) for kind, values in kinds.items()}

    def as_dict(self) -> dict[str, Any]:
        """What a report quotes: the number, and the misses that produced it."""
        return {
            "total": self.total,
            "caught": self.caught,
            "rate": round(self.rate, 4),
            "per_kind": {kind: round(value, 4) for kind, value in self.per_kind().items()},
            "missed": [item.to_dict() for item in self.missed],
            "outcomes": [item.to_dict() for item in self.outcomes],
        }

    def summary_ar(self) -> str:
        """One Arabic sentence a person can act on."""
        if not self.total:
            return "مفيش أخطاء مزروعة في التشغيل ده، فمفيش معدل كشف مقاس"
        return (
            f"اتزرع {self.total} خطأ، اتكشف منهم {self.caught} "
            f"({self.rate:.0%}) بالكود المتوقع نفسه"
        )


def measure_gate(seeds: Sequence[Seed] | None = None) -> DetectionReport:
    """Plant each seed, run the import gate, and record what fired."""
    outcomes: list[Outcome] = []
    for seed in seeds if seeds is not None else gate_seeds():
        found, _notes, _checks = inspect_table(
            seed.headers, seed.rows, subject=f"seed-{seed.kind}.csv", delimiter=seed.delimiter
        )
        outcomes.append(
            Outcome(
                kind=seed.kind,
                code=seed.code,
                caught=seed.caught_by(found),
                fired=tuple(item.code for item in found),
                note_ar=seed.note_ar,
            )
        )
    return DetectionReport(outcomes=tuple(outcomes))


@dataclass(frozen=True, slots=True)
class InvoiceSeed:
    """A planted arithmetic defect in a document that otherwise closes."""

    kind: str
    code: str
    note_ar: str
    lines: tuple[LineItem, ...]
    subtotal: str
    tax: str = "14.00"
    total: str = "114.00"


def _clean_lines() -> tuple[LineItem, ...]:
    return (
        LineItem(
            index=1, quantity=Decimal("2"), unit_price=Decimal("25.00"), line_total=Decimal("50.00")
        ),
        LineItem(
            index=2, quantity=Decimal("1"), unit_price=Decimal("50.00"), line_total=Decimal("50.00")
        ),
    )


def invoice_seeds() -> list[InvoiceSeed]:
    """The arithmetic defects: a line that does not multiply, a subtotal that lies."""
    broken_line = (
        LineItem(
            index=1, quantity=Decimal("2"), unit_price=Decimal("25.00"), line_total=Decimal("48.00")
        ),
        LineItem(
            index=2, quantity=Decimal("1"), unit_price=Decimal("50.00"), line_total=Decimal("50.00")
        ),
    )
    return [
        InvoiceSeed(
            kind="line_total",
            code="OMNI-VAL-031",
            note_ar="الكمية × السعر مش مساوية لإجمالي البند",  # noqa: RUF001 - the Arabic note uses the multiplication sign
            lines=broken_line,
            subtotal="100.00",
        ),
        InvoiceSeed(
            kind="lines_sum",
            code="OMNI-VAL-030",
            note_ar="مجموع البنود مش مساوي للإجمالي الفرعي",
            lines=_clean_lines(),
            subtotal="99.00",
        ),
        InvoiceSeed(
            kind="tax_amount",
            code="OMNI-VAL-032",
            note_ar="الضريبة مش مساوية للوعاء × النسبة",  # noqa: RUF001 - the Arabic note uses the multiplication sign
            lines=_clean_lines(),
            subtotal="100.00",
            tax="15.00",
        ),
    ]


def measure_invoice(seeds: Sequence[InvoiceSeed] | None = None) -> DetectionReport:
    """Plant each arithmetic seed and record the code that fired."""
    outcomes: list[Outcome] = []
    for seed in seeds if seeds is not None else invoice_seeds():
        result = validate_invoice_math(
            items=seed.lines,
            subtotal=Decimal(seed.subtotal),
            tax=Decimal(seed.tax),
            tax_rate=Decimal("0.14"),
            total=Decimal(seed.total),
        )
        outcomes.append(
            Outcome(
                kind=seed.kind,
                code=seed.code,
                caught=any(item.code == seed.code for item in result.findings),
                fired=tuple(item.code for item in result.findings),
                note_ar=seed.note_ar,
            )
        )
    return DetectionReport(outcomes=tuple(outcomes))


def measure_all() -> DetectionReport:
    """Every seed in one number, which is the number a report should quote."""
    return DetectionReport(outcomes=(*measure_gate().outcomes, *measure_invoice().outcomes))


__all__ = [
    "CLEAN_HEADERS",
    "CLEAN_ROWS",
    "DetectionReport",
    "InvoiceSeed",
    "Outcome",
    "Seed",
    "gate_seeds",
    "invoice_seeds",
    "measure_all",
    "measure_gate",
    "measure_invoice",
]
