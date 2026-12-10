"""What the extraction path does when OCR mangles Arabic-Indic numerals.

Measured 2026-12-10: tesseract's Arabic model returns ``Yk TV`` for
``١٢٬٣٤٥٫٦٧`` on a clean render, and on page 4 of the income-tax law it drops the
numerals out of the sentence and leaves fragments like ``30ر0`` behind. The
pipeline must never turn that into an amount: a page whose numbers were not read
is reported with no amount, never with a confident wrong one. A wrong total that
looks confident is the most expensive thing this path can produce.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from omni.extract.documents import extract_fields
from omni.extract.models import BBox, TextLine
from omni.extract.ocr import available_languages

#: What tesseract 4.1 with tessdata_fast ``ara`` actually returned for the line
#: ``الإجمالي ١٢٬٣٤٥٫٦٧ ج.م`` on a clean 56 px render, verbatim.
MANGLED_LINE = "\u200eYk TV\u200f ج.م"
#: A fragment tesseract left behind on the real page, next to a dropped number.
FRAGMENT_LINE = "30ر0"

AMOUNT_FIELDS = ("subtotal", "tax", "total", "opening_balance", "closing_balance")


def _line(text: str, y: int) -> TextLine:
    return TextLine(text=text, bbox=BBox(x0=10, y0=y, x1=600, y1=y + 20), page=1)


def test_mangled_ocr_digits_do_not_become_an_amount() -> None:
    """The label is there, the digits came back as letters: no amount, no guess."""
    lines = [
        _line("الإجمالي", 20),
        _line(MANGLED_LINE, 50),
        _line(FRAGMENT_LINE, 80),
    ]
    values = extract_fields(lines, AMOUNT_FIELDS, ocr=True, confidences={1: 0.94})
    amounts = [value for value in values if value.field in AMOUNT_FIELDS]
    assert amounts
    for value in amounts:
        assert value.value is None, f"{value.field} invented {value.value!r} from {value.raw!r}"
        assert value.confidence == 0.0


@pytest.mark.skipif("ara" not in available_languages(), reason="Arabic tesseract data is absent")
def test_a_real_ocr_pass_does_not_invent_an_amount(tmp_path: Path) -> None:
    """A real Arabic OCR pass over a rendered invoice reports no amount, not a wrong one."""
    image_module = pytest.importorskip("PIL.Image")
    draw_module = pytest.importorskip("PIL.ImageDraw")
    font_module = pytest.importorskip("PIL.ImageFont")
    font_path = _arabic_font()
    if font_path is None:
        pytest.skip("no Arabic font on this machine")

    from omni.extract.engine import ExtractOptions, extract_document

    image = image_module.new("RGB", (1654, 2339), "white")
    draw = draw_module.Draw(image)
    font = font_module.truetype(font_path, 64)
    draw.text((200, 300), "فاتورة ضريبية", font=font, fill="black")
    draw.text((200, 500), "الإجمالي", font=font, fill="black")
    draw.text((200, 620), "١٢٬٣٤٥٫٦٧ ج.م", font=font, fill="black")
    png = tmp_path / "invoice-ar.png"
    image.save(png)

    import pymupdf

    pdf = tmp_path / "invoice-ar-scan.pdf"
    document = pymupdf.open()
    page = document.new_page(width=595, height=842)
    page.insert_image(pymupdf.Rect(0, 0, 595, 842), filename=str(png))
    document.save(pdf)
    document.close()

    result = extract_document(pdf, ExtractOptions(ocr=True, lang="ara+eng", isolate=False, dpi=200))
    assert result.report.ocr_pages == 1
    amounts = [value for value in result.report.fields if value.field in AMOUNT_FIELDS]
    assert amounts, "the report carries the amount fields even when they are empty"
    for value in amounts:
        assert value.value is None, f"{value.field} read {value.value!r} from {value.raw!r}"
        assert value.confidence == 0.0


def _arabic_font() -> str | None:
    """One Arabic font on this machine, or ``None`` when there is none."""
    candidates = sorted(Path("/usr/share/fonts").rglob("Noto*Naskh*Arabic*.ttf"))
    candidates += sorted(Path("/usr/share/fonts").rglob("Noto*Sans*Arabic*.ttf"))
    for path in candidates:
        if "Bold" not in path.name and "Thin" not in path.name:
            return str(path)
    return None
