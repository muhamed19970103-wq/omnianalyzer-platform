"""Where a page shows a signature or a stamp, and what evidence said so.

Nothing here guesses. A mark is reported only when the file itself carries the
evidence: an AcroForm signature field, a placed image whose size and position
match how a signature or a stamp is put on a page, or a word that names one.
Each mark carries the method that found it, so a reader can disagree with the
call instead of having to trust it.

The thresholds are written down as constants with the reason beside them,
because a detector whose numbers live inside a comparison cannot be argued
with or tested at its boundary.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import pymupdf

from omni.extract.models import BBox

#: A signature or a stamp is small next to the page. Below this fraction of the
#: page area it is a logo or a speck; above the upper bound it is a picture.
MIN_MARK_AREA_FRACTION = 0.004
MAX_MARK_AREA_FRACTION = 0.25

#: Marks are put at the bottom of a page in practice. A box that starts above
#: this fraction of the page height is a figure in the body, not a mark.
BOTTOM_START_FRACTION = 0.55

#: A handwritten signature is wide and flat; a stamp is closer to square. This
#: is the width-to-height ratio that separates them.
WIDE_ASPECT = 2.0

#: The words a page uses to name a signature or a stamp, in both languages the
#: product is sold in. Matched case-insensitively against whole words.
MARK_WORDS = frozenset(
    {
        "signature",
        "signed",
        "sign",
        "signatory",
        "stamp",
        "seal",
        "approved",
        "authorised",
        "authorized",
        "توقيع",
        "التوقيع",
        "توقيعات",
        "ختم",
        "الختم",
        "خاتم",
        "معتمد",
        "معتمدة",
    }
)

#: What a mark's ``kind`` may be. A caller that switches on this gets a loud
#: error for a value it has not been taught, instead of a silent default.
KINDS = frozenset(
    {"digital-signature", "signature-field", "signature-image", "stamp-image", "text-marker"}
)


@dataclass(frozen=True, slots=True)
class SignatureMark:
    """One place a page shows a signature or a stamp."""

    kind: str
    page: int
    bbox: BBox
    method: str
    detail: str = ""

    def __post_init__(self) -> None:
        """Refuse a kind the rest of the code has no branch for."""
        if self.kind not in KINDS:
            raise ValueError(f"unknown signature mark kind: {self.kind!r}")

    def to_dict(self) -> dict[str, Any]:
        """Serialise for the extraction report, with the evidence that found it."""
        return {
            "kind": self.kind,
            "page": self.page,
            "bbox": self.bbox.to_dict(),
            "method": self.method,
            "detail": self.detail,
        }


def _field_is_signed(document: pymupdf.Document, xref: int) -> bool:
    """True when a signature field carries a value, which is a signature dict."""
    try:
        kind, _value = document.xref_get_key(xref, "V")
    except Exception:  # an unreadable object is not evidence of a signature
        return False
    return kind not in {"null", "none", ""}


def digitally_signed(document: pymupdf.Document) -> bool:
    """True when at least one signature field in the file carries a signature.

    The document-level flag cannot answer this. Measured on PyMuPDF 1.28.2: a
    file saved with one empty signature field reports ``get_sigflags() == 3``,
    and bit 2 there means "append only" — that signatures may be appended —
    not "already signed". A file with no field at all reports -1, and -1 has
    the same bit set. So the answer comes from the field itself: a signature
    field is signed when its ``/V`` holds a signature dictionary.
    """
    try:
        if int(document.get_sigflags()) < 0:
            return False
    except Exception:  # a damaged trailer must not stop the rest of the report
        return False
    for page in document:
        try:
            widgets = tuple(page.widgets() or ())
        except Exception:
            continue
        for widget in widgets:
            if widget.field_type != pymupdf.PDF_WIDGET_TYPE_SIGNATURE:
                continue
            if _field_is_signed(document, widget.xref):
                return True
    return False


def signature_fields(page: pymupdf.Page, number: int) -> tuple[SignatureMark, ...]:
    """Signature fields the page declares in its AcroForm."""
    marks: list[SignatureMark] = []
    try:
        widgets = tuple(page.widgets() or ())
    except Exception:  # a page whose widget tree is broken carries no fields
        return ()
    for widget in widgets:
        if widget.field_type != pymupdf.PDF_WIDGET_TYPE_SIGNATURE:
            continue
        marks.append(
            SignatureMark(
                kind="signature-field",
                page=number,
                bbox=BBox.from_seq(widget.rect),
                method="acroform:/FT/Sig",
                detail=str(widget.field_name or ""),
            )
        )
    return tuple(marks)


def image_marks(page: pymupdf.Page, number: int) -> tuple[SignatureMark, ...]:
    """Placed images whose size and place look like a signature or a stamp."""
    marks: list[SignatureMark] = []
    page_area = float(page.rect.width) * float(page.rect.height)
    page_height = float(page.rect.height)
    if page_area <= 0:
        return ()
    for info in page.get_image_info():
        box = BBox.from_seq(info.get("bbox", (0, 0, 0, 0)))
        if box.height <= 0 or box.width <= 0:
            continue
        fraction = box.area / page_area
        if not MIN_MARK_AREA_FRACTION <= fraction <= MAX_MARK_AREA_FRACTION:
            continue
        if box.y0 < BOTTOM_START_FRACTION * page_height:
            continue
        aspect = box.width / box.height
        kind = "signature-image" if aspect >= WIDE_ASPECT else "stamp-image"
        marks.append(
            SignatureMark(
                kind=kind,
                page=number,
                bbox=box,
                method=f"image:{box.width:.0f}x{box.height:.0f}",
                detail=f"area={fraction:.1%} of the page",
            )
        )
    return tuple(marks)


def text_marks(page: pymupdf.Page, number: int) -> tuple[SignatureMark, ...]:
    """Words that name a signature or a stamp, with their own boxes."""
    marks: list[SignatureMark] = []
    for entry in page.get_text("words"):
        word = str(entry[4]).strip()
        if not word:
            continue
        folded = word.casefold().strip(":،.,؛;()[]")
        if folded not in MARK_WORDS:
            continue
        marks.append(
            SignatureMark(
                kind="text-marker",
                page=number,
                bbox=BBox.from_seq(entry[:4]),
                method="text:mark-word",
                detail=word,
            )
        )
    return tuple(marks)


def page_marks(page: pymupdf.Page, number: int) -> tuple[SignatureMark, ...]:
    """Every mark one page shows, from all three kinds of evidence."""
    return signature_fields(page, number) + image_marks(page, number) + text_marks(page, number)


def find_marks(document: pymupdf.Document) -> tuple[SignatureMark, ...]:
    """Every mark in the document, in page order.

    A document that is digitally signed gets one ``digital-signature`` mark on
    its first page, because the signature covers the whole file and the file
    does not say which page a person signed.
    """
    marks: list[SignatureMark] = []
    if digitally_signed(document) and document.page_count:
        first = document[0]
        marks.append(
            SignatureMark(
                kind="digital-signature",
                page=1,
                bbox=BBox(0.0, 0.0, float(first.rect.width), float(first.rect.height)),
                method="sigflags:bit2",
                detail="the whole file is signed",
            )
        )
    for index in range(document.page_count):
        marks.extend(page_marks(document[index], index + 1))
    return tuple(marks)
