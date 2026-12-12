"""Value types for PDF and image extraction.

Coordinates are PDF points with the origin at the top-left of the page as
PyMuPDF reports them, so a box from a text layer and a box from an OCR word can
be compared without a transform.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:  # a value type lives with its reader, and this is only a name here
    from omni.extract.signatures import SignatureMark


@dataclass(frozen=True, slots=True)
class BBox:
    """An axis-aligned rectangle in PDF points."""

    x0: float
    y0: float
    x1: float
    y1: float

    @classmethod
    def from_seq(cls, values: Any) -> BBox:
        """Build a box from a four-value sequence (PyMuPDF's rect tuple)."""
        x0, y0, x1, y1 = (float(value) for value in tuple(values)[:4])
        return cls(min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1))

    @property
    def width(self) -> float:
        """Horizontal extent."""
        return self.x1 - self.x0

    @property
    def height(self) -> float:
        """Vertical extent."""
        return self.y1 - self.y0

    @property
    def area(self) -> float:
        """Area in square points."""
        return max(0.0, self.width) * max(0.0, self.height)

    @property
    def center(self) -> tuple[float, float]:
        """Centre point, used to decide which side of a label a value sits on."""
        return ((self.x0 + self.x1) / 2, (self.y0 + self.y1) / 2)

    def union(self, other: BBox) -> BBox:
        """Smallest box containing both."""
        return BBox(
            min(self.x0, other.x0),
            min(self.y0, other.y0),
            max(self.x1, other.x1),
            max(self.y1, other.y1),
        )

    def contains(self, other: BBox, *, tolerance: float = 1.0) -> bool:
        """True when ``other`` lies inside this box (with a small tolerance)."""
        return (
            other.x0 >= self.x0 - tolerance
            and other.y0 >= self.y0 - tolerance
            and other.x1 <= self.x1 + tolerance
            and other.y1 <= self.y1 + tolerance
        )

    def iou(self, other: BBox) -> float:
        """Intersection over union, for matching detected boxes to labels."""
        left = max(self.x0, other.x0)
        top = max(self.y0, other.y0)
        right = min(self.x1, other.x1)
        bottom = min(self.y1, other.y1)
        if right <= left or bottom <= top:
            return 0.0
        inter = (right - left) * (bottom - top)
        total = self.area + other.area - inter
        return inter / total if total else 0.0

    def overlaps(self, other: BBox, *, minimum: float = 0.5) -> bool:
        """True when the smaller box is mostly inside the larger one."""
        smaller = min(self.area, other.area)
        if smaller <= 0:
            return False
        left = max(self.x0, other.x0)
        top = max(self.y0, other.y0)
        right = min(self.x1, other.x1)
        bottom = min(self.y1, other.y1)
        if right <= left or bottom <= top:
            return False
        return (right - left) * (bottom - top) / smaller >= minimum

    def to_dict(self) -> dict[str, float]:
        """Serialise with a stable rounding so reports are diffable."""
        return {
            "x0": round(self.x0, 2),
            "y0": round(self.y0, 2),
            "x1": round(self.x1, 2),
            "y1": round(self.y1, 2),
        }


@dataclass(frozen=True, slots=True)
class Word:
    """One word with its box. ``confidence`` is set only by the OCR path."""

    text: str
    bbox: BBox
    page: int
    confidence: float | None = None
    font: str | None = None
    size: float | None = None

    def to_dict(self) -> dict[str, Any]:
        """Serialise for the report."""
        payload: dict[str, Any] = {
            "text": self.text,
            "bbox": self.bbox.to_dict(),
            "page": self.page,
        }
        if self.confidence is not None:
            payload["confidence"] = round(self.confidence, 4)
        if self.font:
            payload["font"] = self.font
        return payload


@dataclass(frozen=True, slots=True)
class TextLine:
    """A run of words on one baseline."""

    text: str
    bbox: BBox
    page: int
    words: tuple[Word, ...] = ()

    @classmethod
    def from_words(cls, words: list[Word], page: int) -> TextLine:
        """Join words left to right (the reading direction is handled upstream)."""
        ordered = sorted(words, key=lambda word: word.bbox.x0)
        box = ordered[0].bbox
        for word in ordered[1:]:
            box = box.union(word.bbox)
        return cls(" ".join(word.text for word in ordered), box, page, tuple(ordered))

    def to_dict(self) -> dict[str, Any]:
        """Serialise for the report."""
        return {"text": self.text, "bbox": self.bbox.to_dict(), "page": self.page}


@dataclass(frozen=True, slots=True)
class Block:
    """A text or image block, in the order the page reports it."""

    kind: str
    bbox: BBox
    page: int
    text: str = ""
    lines: tuple[TextLine, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        """Serialise without the line detail; the words are in the page payload."""
        return {
            "kind": self.kind,
            "bbox": self.bbox.to_dict(),
            "page": self.page,
            "text": self.text,
        }


@dataclass(slots=True)
class TableGrid:
    """A detected table: cells as text, plus how it was found."""

    page: int
    bbox: BBox
    cells: list[list[str]]
    strategy: str
    ruled: bool
    header: list[str] = field(default_factory=list)
    confidence: float = 0.0
    nested: list[TableGrid] = field(default_factory=list)
    pages: tuple[int, ...] = ()

    @property
    def rows(self) -> int:
        """Number of rows including the header."""
        return len(self.cells)

    @property
    def columns(self) -> int:
        """Number of columns (the widest row)."""
        return max((len(row) for row in self.cells), default=0)

    def to_dict(self, *, with_cells: bool = True) -> dict[str, Any]:
        """Serialise; ``with_cells=False`` keeps the report readable."""
        payload: dict[str, Any] = {
            "page": self.page,
            "pages": list(self.pages) or [self.page],
            "bbox": self.bbox.to_dict(),
            "strategy": self.strategy,
            "ruled": self.ruled,
            "rows": self.rows,
            "columns": self.columns,
            "header": list(self.header),
            "confidence": round(self.confidence, 4),
            "nested": [table.to_dict(with_cells=False) for table in self.nested],
        }
        if with_cells:
            payload["cells"] = [list(row) for row in self.cells]
        return payload


@dataclass(frozen=True, slots=True)
class FormField:
    """One interactive form field as stored in the PDF."""

    name: str
    kind: str
    value: str
    page: int
    bbox: BBox | None = None
    options: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        """Serialise for the report."""
        return {
            "name": self.name,
            "kind": self.kind,
            "value": self.value,
            "page": self.page,
            "bbox": self.bbox.to_dict() if self.bbox else None,
            "options": list(self.options),
        }


@dataclass(frozen=True, slots=True)
class ExtractedValue:
    """One field read out of a document, with where it came from and how sure we are."""

    field: str
    value: str | None
    confidence: float
    method: str
    page: int | None = None
    bbox: BBox | None = None
    raw: str = ""
    validated: bool | None = None
    note: str = ""

    def to_dict(self) -> dict[str, Any]:
        """Serialise for the report."""
        return {
            "field": self.field,
            "value": self.value,
            "confidence": round(self.confidence, 4),
            "method": self.method,
            "page": self.page,
            "bbox": self.bbox.to_dict() if self.bbox else None,
            "raw": self.raw,
            "validated": self.validated,
            "note": self.note,
        }


@dataclass(frozen=True, slots=True)
class ReviewItem:
    """A value a human should confirm before it is trusted."""

    field: str
    reason: str
    confidence: float
    page: int | None = None
    bbox: BBox | None = None
    candidates: tuple[str, ...] = ()
    value: str | None = None

    def to_dict(self) -> dict[str, Any]:
        """Serialise for the review queue."""
        return {
            "field": self.field,
            "reason": self.reason,
            "confidence": round(self.confidence, 4),
            "page": self.page,
            "bbox": self.bbox.to_dict() if self.bbox else None,
            "candidates": list(self.candidates),
            "value": self.value,
        }


@dataclass(slots=True)
class PageLayout:
    """Everything read from one page."""

    number: int
    width: float
    height: float
    rotation: int
    words: tuple[Word, ...]
    blocks: tuple[Block, ...]
    has_text: bool
    image_count: int
    tables: tuple[TableGrid, ...] = ()
    method: str = "text"
    # True once table detection actually ran on this page. It separates "the
    # page was examined and holds no table" from "nobody looked", which are
    # different facts and must not read the same in a report.
    tables_checked: bool = False

    @property
    def table_strategy(self) -> str | None:
        """How this page's tables were found: ``lines``, ``text``, ``words``, ``none``.

        ``None`` means table detection never ran on this page, which is not the
        same as finding nothing.
        """
        if not self.tables_checked:
            return None
        if not self.tables:
            return "none"
        return "/".join(sorted({table.strategy for table in self.tables}))

    @property
    def text(self) -> str:
        """Page text in block order."""
        return "\n".join(block.text for block in self.blocks if block.kind == "text").strip()

    def to_dict(self, *, with_words: bool = False) -> dict[str, Any]:
        """Serialise; words are opt-in because a scanned page has hundreds."""
        payload: dict[str, Any] = {
            "number": self.number,
            "width": round(self.width, 2),
            "height": round(self.height, 2),
            "rotation": self.rotation,
            "has_text": self.has_text,
            "image_count": self.image_count,
            "method": self.method,
            "word_count": len(self.words),
            "tables": [table.to_dict(with_cells=False) for table in self.tables],
            "table_strategy": self.table_strategy,
        }
        if with_words:
            payload["words"] = [word.to_dict() for word in self.words]
        return payload


@dataclass(slots=True)
class DocumentReport:
    """What the extractor learned about one document."""

    source_path: str
    source_sha256: str
    source_bytes: int
    pages: int
    digital_pages: int
    scanned_pages: int
    kind: str
    fields: tuple[ExtractedValue, ...] = ()
    tables: tuple[TableGrid, ...] = ()
    form_fields: tuple[FormField, ...] = ()
    review: tuple[ReviewItem, ...] = ()
    arithmetic: tuple[dict[str, Any], ...] = ()
    issues: tuple[dict[str, Any], ...] = ()
    seconds: float = 0.0
    ocr_pages: int = 0
    ocr_engine: str = ""
    # Every place a page shows a signature or a stamp. Empty on a document with
    # none, and then the key is left out of the report entirely: a reader that
    # has never heard of signature marks sees the same dictionary as before.
    signature_marks: tuple[SignatureMark, ...] = ()

    def to_dict(self, *, with_cells: bool = True) -> dict[str, Any]:
        """Serialise for the report and the CLI."""
        payload: dict[str, Any] = {
            "source_path": self.source_path,
            "source_sha256": self.source_sha256,
            "source_bytes": self.source_bytes,
            "pages": self.pages,
            "digital_pages": self.digital_pages,
            "scanned_pages": self.scanned_pages,
            "kind": self.kind,
            "ocr_pages": self.ocr_pages,
            "ocr_engine": self.ocr_engine,
            "seconds": round(self.seconds, 3),
            "fields": [value.to_dict() for value in self.fields],
            "tables": [table.to_dict(with_cells=with_cells) for table in self.tables],
            "form_fields": [field.to_dict() for field in self.form_fields],
            "review": [item.to_dict() for item in self.review],
            "arithmetic": list(self.arithmetic),
            "issues": list(self.issues),
        }
        if self.signature_marks:
            payload["signature_marks"] = [mark.to_dict() for mark in self.signature_marks]
        return payload


@dataclass(slots=True)
class ExtractionResult:
    """The report plus the page layouts that produced it."""

    report: DocumentReport
    pages: tuple[PageLayout, ...] = ()

    def to_dict(self, *, with_words: bool = False) -> dict[str, Any]:
        """Serialise the whole extraction."""
        return {
            "report": self.report.to_dict(),
            "pages": [page.to_dict(with_words=with_words) for page in self.pages],
        }
