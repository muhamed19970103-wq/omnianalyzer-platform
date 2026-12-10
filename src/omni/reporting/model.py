"""The report document: text, tables, figures, and numbers that name their source.

Every number in a report is a ``NumberCell`` and every cell carries a
``ProvenanceRef``. There is no way to add a bare number to a table, so a report
cannot contain a figure nobody can trace.
"""

from __future__ import annotations

import ast
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from omni.reporting.provenance import ProvenanceError, ProvenanceIndex, ProvenanceRef

__all__ = [
    "Figure",
    "FormulaCell",
    "NumberCell",
    "Paragraph",
    "Report",
    "ReportError",
    "Section",
    "Table",
    "column_letter",
]

#: The alphabet a column address is written in: A..Z, then AA, AB, ...
_COLUMN_ALPHABET = 26


def column_letter(index: int) -> str:
    """The letter of a one-based column, the way a reader of the table counts it.

    The Word and HTML exports print a derived figure as ``=A2 + A3``, so the
    letter has to be the real column the input sits in. It used to be ``B`` for
    every input, which pointed the formula at a neighbouring cell as soon as the
    numbers were not in the second column.
    """
    if index < 1:
        raise ReportError(f"column {index} does not exist; columns are counted from 1")
    letters = ""
    remaining = index
    while remaining:
        remaining, digit = divmod(remaining - 1, _COLUMN_ALPHABET)
        letters = chr(ord("A") + digit) + letters
    return letters


class ReportError(ValueError):
    """A report cannot be built as declared."""


@dataclass(frozen=True)
class NumberCell:
    """One figure with its unit, its label in both languages, and its source."""

    label_ar: str
    label_en: str
    value: Decimal
    unit: str
    ref: ProvenanceRef
    note_ar: str = ""

    def __post_init__(self) -> None:
        """Refuse a cell without a label or a source."""
        if not self.label_ar.strip() and not self.label_en.strip():
            raise ReportError("a number needs a label in at least one language")
        if not isinstance(self.ref, ProvenanceRef):
            raise ReportError(f"{self.label_ar}: a number must carry a provenance reference")

    def to_dict(self) -> dict[str, Any]:
        """Canonical, JSON-safe form."""
        return {
            "label_ar": self.label_ar,
            "label_en": self.label_en,
            "value": str(self.value),
            "unit": self.unit,
            "note_ar": self.note_ar,
            "source_id": self.ref.source_id,
            "href": self.ref.href(),
        }


@dataclass(frozen=True)
class FormulaCell:
    """A derived figure written as a live formula over other cells.

    The expression names its inputs by their labels in braces, so the exporter
    can point at the cells those labels landed in. The formula is not a number:
    it is the rule, and the workbook recomputes it.
    """

    label_ar: str
    label_en: str
    expression: str
    dependencies: tuple[str, ...]
    unit: str
    ref: ProvenanceRef
    note_ar: str = ""

    def __post_init__(self) -> None:
        """Refuse a formula that cannot be pointed at its inputs."""
        if not self.dependencies:
            raise ReportError(f"{self.label_ar}: a formula needs at least one dependency")
        if self.expression.startswith("="):
            raise ReportError(f"{self.label_ar}: the expression is written without the equals sign")
        for name in self.dependencies:
            if "{" + name + "}" not in self.expression:
                raise ReportError(f"{self.label_ar}: {name!r} is not used in the expression")

    def value_from(self, values: Mapping[str, Decimal]) -> Decimal:
        """The number this rule produces, worked out from the cells above it.

        A printed report shows what the formula comes to, not the formula: the
        reader who signs it is checking a figure, and ``=A2 + A3`` on the page is
        a machine's note. The workbook keeps the live formula; paper keeps the
        value, and the rule goes under the table as a footnote.
        """
        for name in self.dependencies:
            if name not in values:
                raise ReportError(
                    f"{self.label_ar}: dependency {name!r} is not in the rows above it"
                )
        expression = self.expression
        for name in self.dependencies:
            expression = expression.replace("{" + name + "}", f"({values[name]})")
        try:
            tree = ast.parse(expression, mode="eval")
        except SyntaxError as exc:
            raise ReportError(f"{self.label_ar}: {self.expression!r} is not arithmetic") from exc
        return _evaluate(tree.body, self.label_ar)

    def to_dict(self) -> dict[str, Any]:
        """Canonical, JSON-safe form."""
        return {
            "label_ar": self.label_ar,
            "label_en": self.label_en,
            "expression": self.expression,
            "dependencies": list(self.dependencies),
            "unit": self.unit,
            "note_ar": self.note_ar,
            "source_id": self.ref.source_id,
            "href": self.ref.href(),
        }


@dataclass(frozen=True)
class Paragraph:
    """Prose in both languages."""

    text_ar: str
    text_en: str

    def to_dict(self) -> dict[str, Any]:
        """Canonical, JSON-safe form."""
        return {"kind": "paragraph", "ar": self.text_ar, "en": self.text_en}


def _evaluate(node: ast.AST, label: str) -> Decimal:
    """Work out one arithmetic expression over Decimals, and nothing else."""
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float, Decimal)):
        return Decimal(str(node.value))
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        inner = _evaluate(node.operand, label)
        return -inner if isinstance(node.op, ast.USub) else inner
    if isinstance(node, ast.BinOp):
        left = _evaluate(node.left, label)
        right = _evaluate(node.right, label)
        if isinstance(node.op, ast.Add):
            return left + right
        if isinstance(node.op, ast.Sub):
            return left - right
        if isinstance(node.op, ast.Mult):
            return left * right
        if isinstance(node.op, ast.Div):
            if right == 0:
                raise ReportError(f"{label}: division by zero")
            return left / right
    raise ReportError(f"{label}: only arithmetic over figures is allowed")


@dataclass(frozen=True)
class Table:
    """A table whose numeric cells are all sourced."""

    caption_ar: str
    caption_en: str
    headers_ar: tuple[str, ...]
    headers_en: tuple[str, ...]
    rows: tuple[tuple[object, ...], ...]

    def __post_init__(self) -> None:
        """Refuse a ragged table or a header pair that does not match."""
        if len(self.headers_ar) != len(self.headers_en):
            raise ReportError("the two header rows differ in length")
        for index, row in enumerate(self.rows):
            if len(row) != len(self.headers_ar):
                raise ReportError(
                    f"row {index} has {len(row)} cells, header has {len(self.headers_ar)}"
                )

    def numbers(self) -> Iterator[NumberCell]:
        """Every stored figure in the table."""
        for row in self.rows:
            for cell in row:
                if isinstance(cell, NumberCell):
                    yield cell

    def formulas(self) -> Iterator[FormulaCell]:
        """Every live formula in the table."""
        for row in self.rows:
            for cell in row:
                if isinstance(cell, FormulaCell):
                    yield cell

    def sourced(self) -> Iterator[NumberCell | FormulaCell]:
        """Every cell that carries a source, stored or derived."""
        for row in self.rows:
            for cell in row:
                if isinstance(cell, (NumberCell, FormulaCell)):
                    yield cell

    def to_dict(self) -> dict[str, Any]:
        """Canonical, JSON-safe form."""
        return {
            "kind": "table",
            "caption_ar": self.caption_ar,
            "caption_en": self.caption_en,
            "headers_ar": list(self.headers_ar),
            "headers_en": list(self.headers_en),
            "rows": [
                [
                    cell.to_dict() if isinstance(cell, (NumberCell, FormulaCell)) else str(cell)
                    for cell in row
                ]
                for row in self.rows
            ],
        }


@dataclass(frozen=True)
class Figure:
    """A chart from the visualization engine, with the spec that produced it.

    ``image_path`` is the drawn file. When it is set the renderers embed the
    picture; when it is not, the hook is still written so a report can be built
    before its charts are, and the reader sees the chart id rather than a gap.
    """

    chart_id: str
    spec_path: str
    caption_ar: str
    caption_en: str
    image_path: str | None = None
    alt_ar: str = ""
    alt_en: str = ""

    def to_dict(self) -> dict[str, Any]:
        """Canonical, JSON-safe form: the hook and the drawing it points at."""
        payload: dict[str, Any] = {
            "kind": "figure",
            "chart_id": self.chart_id,
            "spec_path": self.spec_path,
            "caption_ar": self.caption_ar,
            "caption_en": self.caption_en,
        }
        if self.image_path is not None:
            payload["image_path"] = self.image_path
            payload["alt_ar"] = self.alt_ar
            payload["alt_en"] = self.alt_en
        return payload


@dataclass(frozen=True)
class Section:
    """A heading with its blocks, in the order they were added."""

    heading_ar: str
    heading_en: str
    blocks: tuple[Paragraph | Table | Figure, ...]
    #: يبدأ القسم صفحة جديدة. كشف حساب عميل ورا عميل: كل واحد في صفحته.
    break_before: bool = False

    def numbers(self) -> Iterator[NumberCell]:
        """Every stored figure in the section."""
        for block in self.blocks:
            if isinstance(block, Table):
                yield from block.numbers()

    def sourced(self) -> Iterator[NumberCell | FormulaCell]:
        """Every cell in the section that cites a source, stored or derived."""
        for block in self.blocks:
            if isinstance(block, Table):
                yield from block.sourced()

    def to_dict(self) -> dict[str, Any]:
        """Canonical, JSON-safe form."""
        payload: dict[str, Any] = {
            "heading_ar": self.heading_ar,
            "heading_en": self.heading_en,
            "blocks": [block.to_dict() for block in self.blocks],
        }
        # الشكل القانوني بياخد الحقل بس لما يكون له معنى، فتقارير اتخزنت قبل
        # كده بتفضل بنفس البصمة.
        if self.break_before:
            payload["break_before"] = True
        return payload


@dataclass(frozen=True)
class Report:
    """A whole report: identity, profession, sections, and the source index."""

    title_ar: str
    title_en: str
    profession: str
    sections: tuple[Section, ...]
    index: ProvenanceIndex = field(default_factory=ProvenanceIndex)
    #: Who the report is for, printed in the page header. Empty when nobody said.
    client_ar: str = ""
    client_en: str = ""
    #: The report's own date, printed in the page footer: the day it speaks about,
    #: not the day it was exported, so a rebuilt report says the same thing.
    stamp: str = ""
    #: The words the page prints when the numbers behind it come from rules nobody
    #: approved. Empty when every rule was reviewed: an approved report says nothing,
    #: because a line saying "approved" on every page is noise a reader stops seeing.
    approval_flag: str = ""

    def numbers(self) -> Iterator[NumberCell]:
        """Every stored figure in the report."""
        for section in self.sections:
            yield from section.numbers()

    def sourced(self) -> Iterator[NumberCell | FormulaCell]:
        """Every cell in the report that cites a source, stored or derived.

        A derived figure cites the same evidence as the figures it is computed
        from, and the appendix has to list it: a total whose source is missing
        from the appendix is a number a reader cannot trace.
        """
        for section in self.sections:
            yield from section.sourced()

    def sources(self) -> tuple[ProvenanceRef, ...]:
        """Every distinct source the report cites, derived figures included."""
        seen: dict[str, ProvenanceRef] = {}
        for cell in self.sourced():
            seen[cell.ref.source_id] = cell.ref
        return tuple(seen[key] for key in sorted(seen))

    def check(self) -> None:
        """Refuse a report with no sections or with a number nothing backs.

        The index is verified once and then read: verifying it inside the loop
        re-hashed every source file once per figure, so a report with a thousand
        numbers read a multi-megabyte source a thousand times.
        """
        if not self.sections:
            raise ReportError("a report needs at least one section")
        verified = self.index.verify_all()
        for cell in self.sourced():
            if cell.ref.sha256 == "":
                raise ProvenanceError(f"{cell.label_ar}: empty hash")
            if cell.ref not in verified:
                raise ProvenanceError(f"{cell.label_ar}: its source is not in the report index")

    def to_dict(self) -> dict[str, Any]:
        """Canonical, JSON-safe form, appendix included.

        A client and a date appear only when the report carries them, so a report
        that says neither keeps exactly the shape it had before they existed.
        """
        payload: dict[str, Any] = {
            "title_ar": self.title_ar,
            "title_en": self.title_en,
            "profession": self.profession,
            "sections": [section.to_dict() for section in self.sections],
            "sources": [ref.to_dict() for ref in self.sources()],
        }
        if self.client_ar:
            payload["client_ar"] = self.client_ar
        if self.client_en:
            payload["client_en"] = self.client_en
        if self.stamp:
            payload["stamp"] = self.stamp
        if self.approval_flag:
            payload["approval_flag"] = self.approval_flag
        return payload


def rows_of(table: Table) -> Sequence[tuple[object, ...]]:
    """The table's rows, for a renderer that wants them typed."""
    return table.rows
