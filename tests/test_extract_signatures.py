"""Signature and stamp detection: what it reports, and what it refuses to report.

Two fixtures are written as raw PDF bytes by hand, with a base-14 font and no
library involved, so the text path is measured against a file this codebase did
not generate. The image fixtures need a real placed image, which is built with
PyMuPDF; the assertions there are about the geometry the file records, not about
anything the detector computed.
"""

from __future__ import annotations

from pathlib import Path

import pymupdf
import pytest

from omni.extract.models import BBox
from omni.extract.signatures import (
    MAX_MARK_AREA_FRACTION,
    WIDE_ASPECT,
    SignatureMark,
    digitally_signed,
    find_marks,
    image_marks,
    page_marks,
    text_marks,
)


def _raw_pdf(content: bytes, *, width: int = 595, height: int = 842) -> bytes:
    """A one-page PDF written by hand, with Helvetica and one content stream."""
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 "
        + f"{width} {height}".encode()
        + b"] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Length " + str(len(content)).encode() + b" >>\nstream\n" + content + b"\nendstream",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for index, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{index} 0 obj\n".encode() + body + b"\nendobj\n"
    start = len(out)
    out += f"xref\n0 {len(objects) + 1}\n".encode()
    out += b"0000000000 65535 f \n"
    for offset in offsets:
        out += f"{offset:010d} 00000 n \n".encode()
    out += b"trailer\n<< /Size " + str(len(objects) + 1).encode() + b" /Root 1 0 R >>\n"
    out += b"startxref\n" + str(start).encode() + b"\n%%EOF\n"
    return bytes(out)


def _image_pdf(path: Path, *, width: float, height: float, x0: float, y0: float) -> Path:
    """A page carrying one solid image at a chosen size and place."""
    pixmap = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 40, 40), False)
    pixmap.set_rect(pixmap.irect, (200, 30, 30))
    png = pixmap.tobytes("png")
    document = pymupdf.open()
    page = document.new_page(width=595, height=842)
    page.insert_image(pymupdf.Rect(x0, y0, x0 + width, y0 + height), stream=png)
    document.save(str(path))
    document.close()
    return path


def test_a_hand_written_pdf_names_a_signature_in_its_text(tmp_path: Path) -> None:
    """The word is found in a file no code here generated."""
    body = b"BT /F1 12 Tf 1 0 0 1 60 700 Tm (Signature) Tj ET"
    source = tmp_path / "raw.pdf"
    source.write_bytes(_raw_pdf(body))
    with pymupdf.open(str(source)) as document:
        marks = page_marks(document[0], 1)
    markers = [mark for mark in marks if mark.kind == "text-marker"]
    assert [mark.detail for mark in markers] == ["Signature"]


def test_a_hand_written_pdf_without_the_word_reports_nothing(tmp_path: Path) -> None:
    """The negative control: ordinary text is not a signature."""
    body = b"BT /F1 12 Tf 1 0 0 1 60 700 Tm (Total due: 1,240.00) Tj ET"
    source = tmp_path / "plain.pdf"
    source.write_bytes(_raw_pdf(body))
    with pymupdf.open(str(source)) as document:
        assert page_marks(document[0], 1) == ()


class _WordsPage:
    """A page stand-in that answers only ``get_text("words")``.

    Arabic cannot be set in a hand-written PDF with a base-14 font, so the
    Arabic vocabulary is exercised through the one call the matcher makes. The
    folding and stripping under test are the real ones.
    """

    def __init__(self, words: list[str]) -> None:
        self._words = words

    def get_text(self, kind: str) -> list[tuple]:
        """Return ``(x0, y0, x1, y1, word, block, line, index)`` rows."""
        assert kind == "words"
        return [(0.0, 0.0, 10.0, 10.0, word, 0, 0, index) for index, word in enumerate(self._words)]


def test_arabic_words_are_matched_with_their_article_and_punctuation() -> None:
    page = _WordsPage(["التوقيع:", "ختم", "الإجمالي", "Stamp", "المجموع"])
    markers = text_marks(page, 1)  # type: ignore[arg-type]
    assert [mark.detail for mark in markers] == ["التوقيع:", "ختم", "Stamp"]


def test_a_plain_unsigned_file_is_not_reported_as_signed(tmp_path: Path) -> None:
    """``get_sigflags`` answers -1 when no field exists, and -1 has bit 2 set."""
    document = pymupdf.open()
    document.new_page(width=595, height=842)
    source = tmp_path / "plain-sigflags.pdf"
    document.save(str(source))
    document.close()
    with pymupdf.open(str(source)) as reopened:
        assert int(reopened.get_sigflags()) < 0, "the sentinel changed; the guard is stale"
        assert digitally_signed(reopened) is False


def test_a_small_image_at_the_bottom_is_a_stamp(tmp_path: Path) -> None:
    """120 by 120 points on an A4 page is 2.1% of the area, and it is a stamp."""
    source = _image_pdf(tmp_path / "stamp.pdf", width=120, height=120, x0=60, y0=700)
    with pymupdf.open(str(source)) as document:
        marks = image_marks(document[0], 1)
    assert [mark.kind for mark in marks] == ["stamp-image"]
    assert marks[0].bbox.width == pytest.approx(120, abs=1.0)


def test_a_wide_flat_image_at_the_bottom_is_a_signature(tmp_path: Path) -> None:
    """Wider than WIDE_ASPECT is a handwritten signature, not a stamp."""
    source = _image_pdf(tmp_path / "sig.pdf", width=240, height=80, x0=60, y0=720)
    assert WIDE_ASPECT <= 240 / 80
    with pymupdf.open(str(source)) as document:
        marks = image_marks(document[0], 1)
    assert [mark.kind for mark in marks] == ["signature-image"]


def test_an_image_in_the_body_of_the_page_is_not_a_mark(tmp_path: Path) -> None:
    """The same size in the middle of the page is a figure, and stays silent."""
    source = _image_pdf(tmp_path / "figure.pdf", width=120, height=120, x0=60, y0=300)
    with pymupdf.open(str(source)) as document:
        assert image_marks(document[0], 1) == ()


def test_an_image_larger_than_the_upper_bound_is_a_picture(tmp_path: Path) -> None:
    """Above MAX_MARK_AREA_FRACTION the box is a photograph, whatever its place."""
    side = 400
    fraction = (side * side) / (595 * 842)
    assert fraction > MAX_MARK_AREA_FRACTION
    source = _image_pdf(tmp_path / "photo.pdf", width=side, height=side, x0=50, y0=430)
    with pymupdf.open(str(source)) as document:
        assert image_marks(document[0], 1) == ()


def test_a_signature_field_is_reported_with_the_form_evidence(tmp_path: Path) -> None:
    document = pymupdf.open()
    page = document.new_page(width=595, height=842)
    widget = pymupdf.Widget()
    widget.field_type = pymupdf.PDF_WIDGET_TYPE_SIGNATURE
    widget.field_name = "approver"
    widget.rect = pymupdf.Rect(300, 700, 500, 760)
    page.add_widget(widget)
    source = tmp_path / "form.pdf"
    document.save(str(source))
    document.close()
    with pymupdf.open(str(source)) as reopened:
        marks = page_marks(reopened[0], 1)
        assert int(reopened.get_sigflags()) == 3, "PyMuPDF writes 3 for an empty field"
        assert digitally_signed(reopened) is False, "an empty field is not a signed file"
    fields = [mark for mark in marks if mark.kind == "signature-field"]
    assert len(fields) == 1
    assert fields[0].method == "acroform:/FT/Sig"
    assert fields[0].detail == "approver"


def test_a_field_that_carries_a_signature_dictionary_is_signed(tmp_path: Path) -> None:
    """The evidence is the field's /V, not the document flag.

    The dictionary written here is a signature dictionary by shape, not a
    cryptographically valid signature: this test asks whether the reader looks
    at the field, and nothing about whether a certificate verifies.
    """
    document = pymupdf.open()
    page = document.new_page(width=595, height=842)
    widget = pymupdf.Widget()
    widget.field_type = pymupdf.PDF_WIDGET_TYPE_SIGNATURE
    widget.field_name = "approver"
    widget.rect = pymupdf.Rect(300, 700, 500, 760)
    page.add_widget(widget)
    unsigned = tmp_path / "unsigned-shape.pdf"
    document.save(str(unsigned))
    document.close()
    # The field's xref only exists once the file has been written, so the value
    # is set on the saved file and written out again.
    with pymupdf.open(str(unsigned)) as first:
        xref = next(iter(first[0].widgets())).xref
        first.xref_set_key(xref, "V", "<</Type/Sig/Filter/Adobe.PPKLite/ByteRange[0 1 2 3]>>")
        source = tmp_path / "signed-shape.pdf"
        first.save(str(source))
    with pymupdf.open(str(source)) as reopened:
        assert digitally_signed(reopened) is True
        kinds = [mark.kind for mark in find_marks(reopened)]
    assert "digital-signature" in kinds


def test_a_document_with_no_marks_reports_an_empty_tuple(tmp_path: Path) -> None:
    document = pymupdf.open()
    page = document.new_page(width=595, height=842)
    page.insert_text((72, 72), "Invoice 1", fontsize=12)
    source = tmp_path / "empty.pdf"
    document.save(str(source))
    document.close()
    with pymupdf.open(str(source)) as reopened:
        assert find_marks(reopened) == ()


def test_marks_carry_the_page_they_were_found_on(tmp_path: Path) -> None:
    source = _image_pdf(tmp_path / "stamp.pdf", width=120, height=120, x0=60, y0=700)
    with pymupdf.open(str(source)) as document:
        marks = find_marks(document)
    assert [mark.page for mark in marks] == [1]


def test_the_kind_is_a_closed_set() -> None:
    """A caller switching on kind cannot be handed a value nobody taught it."""
    with pytest.raises(ValueError, match="unknown signature mark kind"):
        SignatureMark(kind="stamp", page=1, bbox=BBox(0, 0, 1, 1), method="x")
