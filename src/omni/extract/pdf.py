"""Reading a PDF's own layer: words, blocks, images and page geometry.

This module never guesses. If a page carries text, the text is used and the OCR
path is not entered; if a page carries no text, the page is reported as scanned
and the caller decides whether to render it.
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

import pymupdf

from omni.core.exceptions import OmniError
from omni.extract.models import BBox, Block, PageLayout, TextLine, Word

# A page whose text layer covers less than this many characters is treated as
# scanned: a real invoice page carries hundreds of characters, while a scanned
# page sometimes carries a stray page number from a stamp.
MIN_TEXT_CHARS = 40


class PdfError(OmniError):
    """Raised when a PDF cannot be opened or read."""

    def __init__(
        self, message: str, *, code: str = "OMNI-EXT-010", context: dict[str, Any] | None = None
    ) -> None:
        """Build the error with a taxonomy code and a context mapping."""
        super().__init__(message, code=code, context=context or {})


#: A PDF larger than this is refused before the parser is given the file.
#: PyMuPDF grows its structures with the input: 200 MB of text named ``.pdf``
#: made it ask for 1.1 GB and take 20 seconds before failing, so the size is
#: checked first and the number is written here rather than guessed at the call.
PDF_MAX_BYTES = 128 * 1024 * 1024


def file_sha256(path: Path) -> str:
    """Hash a file without loading it into memory."""
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def open_document(path: Path) -> pymupdf.Document:
    """Open a PDF, translating every failure into a typed error."""
    source = Path(path)
    if not source.exists():
        raise PdfError(
            "the file does not exist", code="OMNI-EXT-011", context={"path": str(source)}
        )
    size = source.stat().st_size
    if size > PDF_MAX_BYTES:
        raise PdfError(
            "the PDF is larger than this reader accepts",
            code="OMNI-EXT-016",
            context={"path": str(source), "size": size, "limit": PDF_MAX_BYTES},
        )
    try:
        document = pymupdf.open(str(source))
    except Exception as exc:
        raise PdfError(
            "the PDF cannot be opened; it may be damaged or password protected",
            code="OMNI-EXT-012",
            context={"path": str(source), "reason": type(exc).__name__},
        ) from exc
    try:
        needs_pass = document.needs_pass
        page_count = document.page_count
    except Exception as exc:  # a file that opens and then fails to describe itself
        document.close()
        raise PdfError(
            "the PDF could not be read after it opened; it may be damaged",
            code="OMNI-EXT-015",
            context={"path": str(source), "reason": type(exc).__name__},
        ) from exc
    if needs_pass:
        document.close()
        raise PdfError(
            "the PDF is password protected",
            code="OMNI-EXT-013",
            context={"path": str(source)},
        )
    if page_count == 0:
        document.close()
        raise PdfError("the PDF has no pages", code="OMNI-EXT-014", context={"path": str(source)})
    return document


def page_words(page: pymupdf.Page, number: int) -> tuple[Word, ...]:
    """Words with boxes, straight from the text layer."""
    words: list[Word] = []
    for entry in page.get_text("words"):
        text = str(entry[4]).strip()
        if not text:
            continue
        words.append(Word(text=text, bbox=BBox.from_seq(entry[:4]), page=number))
    return tuple(words)


def page_blocks(page: pymupdf.Page, number: int) -> tuple[Block, ...]:
    """Text and image blocks with their lines and fonts."""
    blocks: list[Block] = []
    payload = page.get_text("dict")
    for block in payload.get("blocks", []):
        box = BBox.from_seq(block.get("bbox", (0, 0, 0, 0)))
        if block.get("type") == 1:
            blocks.append(Block(kind="image", bbox=box, page=number))
            continue
        lines: list[TextLine] = []
        for line in block.get("lines", []):
            words: list[Word] = []
            for span in line.get("spans", []):
                text = str(span.get("text", ""))
                if not text.strip():
                    continue
                words.append(
                    Word(
                        text=text.strip(),
                        bbox=BBox.from_seq(span.get("bbox", box)),
                        page=number,
                        font=str(span.get("font", "")) or None,
                        size=float(span.get("size", 0.0)) or None,
                    )
                )
            if words:
                lines.append(TextLine.from_words(words, number))
        text = "\n".join(line.text for line in lines)
        blocks.append(Block(kind="text", bbox=box, page=number, text=text, lines=tuple(lines)))
    return tuple(blocks)


def has_text_layer(words: tuple[Word, ...]) -> bool:
    """True when the page carries enough characters to be read as digital text."""
    return sum(len(word.text) for word in words) >= MIN_TEXT_CHARS


def page_layout(page: pymupdf.Page, number: int) -> PageLayout:
    """Everything the text layer offers for one page."""
    words = page_words(page, number)
    blocks = page_blocks(page, number)
    rect = page.rect
    has_text = has_text_layer(words)
    return PageLayout(
        number=number,
        width=float(rect.width),
        height=float(rect.height),
        rotation=int(page.rotation),
        words=words,
        blocks=blocks,
        has_text=has_text,
        image_count=len(page.get_images(full=True)),
        # The method says how the page's words were obtained, and a page with no
        # text layer has none: calling it "text" made the report's counters
        # answer zero for a scan, so the warning never reached the screen.
        method="text" if has_text else "scan",
    )


def render_page_png(page: pymupdf.Page, dpi: int = 300) -> bytes:
    """Render one page to PNG bytes at ``dpi``."""
    pixmap = page.get_pixmap(dpi=dpi, colorspace=pymupdf.csGRAY)
    return pixmap.tobytes("png")


def document_info(document: pymupdf.Document) -> dict[str, Any]:
    """Page count, size of the first page and whether the file is a form."""
    first = document[0]
    return {
        "pages": document.page_count,
        "width": round(float(first.rect.width), 2),
        "height": round(float(first.rect.height), 2),
        "is_form": bool(document.is_form_pdf),
        "metadata": {key: value for key, value in (document.metadata or {}).items() if value},
    }
