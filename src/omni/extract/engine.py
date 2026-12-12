"""The extraction pipeline: one document in, one report out.

Order matters. The text layer is read first and OCR is only entered for pages
that have none, because OCR of a digital page throws away information the file
already contains. Safety is checked at the edges: the file is hashed before and
after, and a run whose source moved is refused.
"""

from __future__ import annotations

import math
import time
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

import pymupdf

from omni.core.errors import issue
from omni.core.exceptions import OmniError
from omni.extract import documents
from omni.extract.forms import form_fields
from omni.extract.layout import (
    group_lines,
    has_real_columns,
    lines_from_blocks,
    reading_order,
    reads_right_to_left,
    repeated_texts,
    split_furniture,
)
from omni.extract.models import (
    DocumentReport,
    ExtractedValue,
    ExtractionResult,
    PageLayout,
    TextLine,
    Word,
)
from omni.extract.ocr import PreprocessOptions, engine_info, ocr_pdf_page
from omni.extract.pdf import file_sha256, open_document, page_layout
from omni.extract.review import build_review_queue
from omni.extract.signatures import find_marks
from omni.extract.tables import detect_page_tables, stitch_multipage, tables_from_words
from omni.extract.workers import WorkerPool, run_isolated

DOCUMENT_FIELDS: dict[str, tuple[str, ...]] = {
    "invoice": ("invoice_number", "date", "vendor", "customer", "subtotal", "tax", "total"),
    "receipt": ("receipt_number", "merchant", "date", "total"),
    "bank_statement": ("account", "date", "opening_balance", "closing_balance"),
    "unknown": ("date", "total"),
}

SCANNED_PAGE_CODE = "OMNI-EXT-101"
OCR_SKIPPED_CODE = "OMNI-EXT-102"
HASH_MOVED_CODE = "OMNI-EXT-103"
OCR_FAILED_CODE = "OMNI-EXT-046"
OCR_NUMBERS_UNVERIFIED_CODE = "OMNI-EXT-104"
NUMERIC_FIELDS = documents.AMOUNT_FIELDS | documents.DATE_FIELDS | documents.REFERENCE_FIELDS


class ExtractError(OmniError):
    """Raised when an extraction cannot be completed safely."""

    def __init__(
        self, message: str, *, code: str = "OMNI-EXT-001", context: dict[str, Any] | None = None
    ) -> None:
        """Build the error with a taxonomy code and a context mapping."""
        super().__init__(message, code=code, context=context or {})


PADDLE_DPI = 200
PADDLE_DPI_FLOOR = 150
#: The most pixels one page may be rendered to before a recogniser sees it.
#: A4 at 600 dpi is 34.8 megapixels, so this leaves room for a large page at a
#: high dpi while refusing the ones that do not fit: PaddleOCR at 300 dpi on a
#: 40 x 60 inch page is 216 megapixels and was measured killing a 2 GiB host
#: with exit 137, which tells the user nothing. The render is grayscale, and the
#: recogniser copies it again, so the pixels here are the floor of the memory
#: the page needs, not the ceiling.
MAX_PAGE_PIXELS = 40_000_000


def page_pixels(width_pt: float, height_pt: float, dpi: int) -> int:
    """How many pixels one page becomes when it is rendered at ``dpi``."""
    return math.ceil(width_pt / 72 * dpi) * math.ceil(height_pt / 72 * dpi)


def refuse_an_oversized_page(number: int, width_pt: float, height_pt: float, dpi: int) -> None:
    """Raise instead of rendering a page the machine cannot hold.

    The error carries both languages, the numbers and the way out, because the
    alternative measured on a small box is a killed process and no message.
    """
    pixels = page_pixels(width_pt, height_pt, dpi)
    if pixels <= MAX_PAGE_PIXELS:
        return
    item = issue("OMNI-PARSE-002", page=number, dpi=dpi, pixels=pixels, limit=MAX_PAGE_PIXELS)
    raise ExtractError(
        f"{item.message_en} / {item.message_ar}: {pixels:,} pixels at {dpi} dpi "
        f"against a limit of {MAX_PAGE_PIXELS:,}. {item.remediation_en} / {item.remediation_ar}",
        code=item.code,
        context=item.context,
    )


@dataclass(slots=True)
class ExtractOptions:
    """Everything the caller may decide about one document."""

    dpi: int = 300
    lang: str = "ara+eng"
    psm: int = 6
    ocr: bool = True
    ocr_engine: str = "tesseract"
    ocr_page_limit: int | None = None
    deskew: bool = True
    denoise: bool = True
    isolate: bool = True
    review_threshold: float = 0.9
    max_pages: int | None = None
    tables: bool = True
    timeout_seconds: float = 180.0
    preprocess: PreprocessOptions = field(default_factory=PreprocessOptions)


def _words_from_payload(payload: dict[str, Any]) -> list[Word]:
    words: list[Word] = []
    for entry in payload.get("words", []):
        text, x0, y0, x1, y1, confidence, page = entry
        from omni.extract.models import BBox  # noqa: PLC0415 - avoids a cycle at import time

        words.append(
            Word(
                text=str(text),
                bbox=BBox(float(x0), float(y0), float(x1), float(y1)),
                page=int(page),
                confidence=float(confidence),
            )
        )
    return words


def _ocr_page(
    path: Path, number: int, options: ExtractOptions, pool: WorkerPool | None
) -> tuple[list[Word], dict[str, Any]]:
    if options.isolate:
        task = "ocr_page_paddle" if options.ocr_engine == "paddle" else "ocr_page"
        payload = {
            "path": str(path),
            "page": number,
            "dpi": PADDLE_DPI if options.ocr_engine == "paddle" else options.dpi,
            "lang": options.lang,
            "psm": options.psm,
            "deskew": options.deskew,
            "denoise": options.denoise,
        }
        outcome = (
            pool.run(task, payload)
            if pool is not None
            else run_isolated(task, payload, timeout=options.timeout_seconds)
        )
        requested_dpi = payload.get("dpi")
        if (
            not outcome.ok
            and options.ocr_engine == "paddle"
            and isinstance(requested_dpi, int)
            and requested_dpi > PADDLE_DPI_FLOOR
        ):
            # 200 dpi reads Arabic-Indic digits that 150 dpi loses, but a heavier
            # page can exhaust this box; the fallback is measured, not assumed.
            payload = {**payload, "dpi": PADDLE_DPI_FLOOR}
            outcome = (
                pool.run(task, payload)
                if pool is not None
                else run_isolated(task, payload, timeout=options.timeout_seconds)
            )
        if not outcome.ok:
            raise ExtractError(
                "OCR failed for a page",
                code=outcome.code or "OMNI-EXT-045",
                context={"page": number, "reason": outcome.error},
            )
        return _words_from_payload(outcome.payload), dict(outcome.payload.get("stats") or {})
    document = open_document(path)
    try:
        page = document[number]
        if options.ocr_engine == "paddle":
            from omni.extract.ocr import ocr_pdf_page_paddle  # noqa: PLC0415 - optional engine

            return ocr_pdf_page_paddle(page, number, dpi=PADDLE_DPI, lang=options.lang)
        words, stats = ocr_pdf_page(
            page,
            number,
            dpi=options.dpi,
            lang=options.lang,
            psm=options.psm,
            preprocess_options=PreprocessOptions(deskew=options.deskew, denoise=options.denoise),
        )
        return words, stats
    finally:
        document.close()


def reading_order_for_page(layout: PageLayout) -> list[TextLine]:
    """Every line on one page, in the order a person reads it.

    A digital page keeps the PDF's own line grouping; a scanned page is grouped
    from its words. Either way the lines are cut at a column gutter first, so a
    two-column page reads down one column before the next.
    """
    if layout.method == "text":
        lines = lines_from_blocks(layout.blocks) or group_lines(layout.words, layout.width)
    else:
        lines = group_lines(layout.words, layout.width)
    if not has_real_columns(lines, layout.width):
        return lines
    return reading_order(lines, layout.width, rtl=reads_right_to_left(lines))


def _page_from_words(number: int, words: list[Word], document: pymupdf.Document) -> PageLayout:
    page = document[number]
    width = float(page.rect.width)
    grouped = group_lines(words, width)
    lines = reading_order(grouped, width, rtl=reads_right_to_left(grouped))
    from omni.extract.models import Block  # noqa: PLC0415 - avoids a cycle at import time

    blocks = tuple(
        Block(kind="text", bbox=line.bbox, page=number, text=line.text, lines=(line,))
        for line in lines
    )
    return PageLayout(
        number=number,
        width=float(page.rect.width),
        height=float(page.rect.height),
        rotation=int(page.rotation),
        words=tuple(words),
        blocks=blocks,
        has_text=bool(words),
        image_count=len(page.get_images(full=True)),
        method="ocr",
    )


def extract_document(path: Path, options: ExtractOptions | None = None) -> ExtractionResult:
    """Read one PDF and report what it contains, field by field."""
    started = time.perf_counter()
    settings = options or ExtractOptions()
    source = Path(path)
    hash_before = file_sha256(source) if source.exists() else ""
    size_before = source.stat().st_size if source.exists() else 0
    document = open_document(source)
    issues: list[dict[str, Any]] = []
    pages: list[PageLayout] = []
    pool = WorkerPool(timeout=settings.timeout_seconds) if settings.isolate else None
    ocr_pages = 0
    form_values: list[Any] = []
    ocr_confidences: dict[int, float] = {}
    ocr_page_numbers: set[int] = set()
    page_total = document.page_count
    limit = min(page_total, settings.max_pages) if settings.max_pages else page_total
    try:
        for number in range(limit):
            page = document[number]
            layout = page_layout(page, number)
            if layout.has_text:
                if settings.tables:
                    layout.tables = tuple(detect_page_tables(page, number))
                    # The page was examined, tables or none: the two facts are
                    # different and the report must be able to tell them apart.
                    layout.tables_checked = True
                pages.append(layout)
                continue
            issues.append(
                {
                    "code": SCANNED_PAGE_CODE,
                    "severity": "info",
                    "message_ar": "صفحة بلا طبقة نص: تُقرأ بالتصوير الضوئي",
                    "message_en": "page has no text layer: read through OCR",
                    "context": {"page": number},
                }
            )
            if not settings.ocr or (
                settings.ocr_page_limit is not None and ocr_pages >= settings.ocr_page_limit
            ):
                issues.append(
                    {
                        "code": OCR_SKIPPED_CODE,
                        "severity": "warning",
                        "message_ar": "صفحة مصوّرة لم تُقرأ: التصوير الضوئي متوقف أو بلغ الحد",
                        "message_en": "scanned page not read: OCR disabled or page limit reached",
                        "context": {"page": number},
                    }
                )
                pages.append(layout)
                continue
            render_dpi = PADDLE_DPI if settings.ocr_engine == "paddle" else settings.dpi
            try:
                refuse_an_oversized_page(number, page.rect.width, page.rect.height, render_dpi)
            except ExtractError as exc:
                # A page the machine cannot hold is reported with its own code and
                # both languages, and the rest of the document still reads. The
                # alternative measured on a 2 GiB box was exit 137 and no message.
                item = issue(exc.code, **exc.context)
                issues.append({**item.to_dict(), "context": dict(item.context)})
                pages.append(layout)
                continue
            try:
                words, stats = _ocr_page(source, number, settings, pool)
            except ExtractError as exc:
                # A page the recogniser cannot finish must not lose the rest of
                # the document: it is reported and left for human review.
                issues.append(
                    {
                        "code": OCR_FAILED_CODE,
                        "severity": "error",
                        "message_ar": "تعذّر قراءة الصفحة المصوّرة: الصفحة مُعلَّمة للمراجعة",
                        "message_en": "the scanned page could not be read: page flagged for review",
                        "context": {
                            "page": number,
                            "reason": str(exc)[:200],
                            "inner_code": exc.code,
                        },
                    }
                )
                pages.append(layout)
                continue
            ocr_pages += 1
            ocr_page_numbers.add(number)
            # The score cannot tell us about digits that never made it into a box.
            issues.append(
                {
                    "code": OCR_NUMBERS_UNVERIFIED_CODE,
                    "severity": "warning",
                    "message_ar": (
                        "قد يحتوي OCR على أرقام خاطئة أو مفقودة. راجع أرقام الصفحة في الأصل."
                    ),
                    "message_en": (
                        "OCR may have misread or omitted numbers. "
                        "Check the numbers on this page against the original."
                    ),
                    "context": {"page": number},
                }
            )
            if stats:
                ocr_confidences[number] = float(stats.get("mean_confidence") or 0.0)
            ocr_layout = _page_from_words(number, words, document)
            if settings.tables:
                ocr_layout.tables = tuple(tables_from_words(words, number))
            pages.append(ocr_layout)
        form_values = form_fields(document)
        # Read before the document closes: the marks come from the same file.
        signature_marks = find_marks(document)
    finally:
        document.close()

    tables = stitch_multipage([table for page in pages for table in page.tables])
    repeated = repeated_texts(pages)
    lines: list[TextLine] = []
    furniture_lines: list[TextLine] = []
    for layout in pages:
        content, furniture = split_furniture(layout, repeated)
        if layout.method == "text":
            # Digital pages keep the PDF's own line grouping: word-level grouping
            # splits shaped Arabic into fragments, the block view keeps it whole.
            block_lines = reading_order_for_page(layout)
            if block_lines:
                content = block_lines
        lines.extend(content)
        furniture_lines.extend(furniture)
    # A running header is where the account number lives, so furniture is read
    # too, but only after the content so a real value wins a tie.
    search_lines = lines + furniture_lines
    full_text = "\n".join(line.text for line in search_lines)
    kind = documents.classify_document(full_text)
    wanted = DOCUMENT_FIELDS.get(kind, DOCUMENT_FIELDS["unknown"])
    ocr_used = ocr_pages > 0
    values = documents.extract_fields(
        search_lines, wanted, ocr=ocr_used, confidences=ocr_confidences
    )
    # A filled form field is stored data, not a guess: it outranks anything read
    # from the text layer for the same field name.
    form_values_by_name = {
        documents.FORM_ALIASES.get(field.name, field.name): field
        for field in form_values
        if field.value
    }
    for index, value in enumerate(values):
        form_field = form_values_by_name.get(value.field)
        if form_field is not None:
            values[index] = ExtractedValue(
                field=value.field,
                value=form_field.value,
                confidence=0.99,
                method="form-field",
                page=form_field.page,
                bbox=form_field.bbox,
                raw=form_field.value,
                validated=True,
                note=f"stored form field {form_field.name!r}",
            )

    values, recovery = documents.recover_decimals(values)
    by_name: dict[str, ExtractedValue] = {value.field: value for value in values}
    arithmetic: list[dict[str, Any]] = []
    problems: list[str] = []
    if kind == "invoice":
        arithmetic, problems = documents.validate_invoice(by_name, tables)
    elif kind == "bank_statement":
        arithmetic, problems = documents.validate_statement(by_name, tables)
    elif kind == "receipt":
        arithmetic, problems = documents.validate_receipt(by_name, tables)
    values = documents.apply_validation(values, problems)
    if recovery is not None:
        arithmetic.insert(0, recovery)

    # Agreement between OCR values is not independent verification. Use page
    # provenance so a digital field in a mixed document is not treated as OCR.
    unverified_numbers = frozenset(
        (value.field, value.page)
        for value in values
        if value.page in ocr_page_numbers
        and value.field in NUMERIC_FIELDS
        and value.method != "form-field"
        and value.value is not None
    )
    values = [
        replace(value, validated=None)
        if (value.field, value.page) in unverified_numbers and value.validated is True
        else value
        for value in values
    ]
    review = build_review_queue(
        values, threshold=settings.review_threshold, unverified_numbers=unverified_numbers
    )

    hash_after = file_sha256(source)
    if hash_before and hash_after != hash_before:
        raise ExtractError(
            "the source file changed while it was being read",
            code=HASH_MOVED_CODE,
            context={"path": str(source), "before": hash_before, "after": hash_after},
        )
    info = engine_info()
    report = DocumentReport(
        source_path=str(source),
        source_sha256=hash_before or hash_after,
        source_bytes=size_before,
        pages=page_total,
        digital_pages=sum(1 for page in pages if page.method == "text"),
        scanned_pages=sum(1 for page in pages if page.method in {"scan", "ocr"}),
        kind=kind,
        fields=tuple(values),
        tables=tuple(tables),
        form_fields=tuple(form_values),
        review=tuple(review),
        arithmetic=tuple(arithmetic),
        issues=tuple(issues),
        seconds=time.perf_counter() - started,
        ocr_pages=ocr_pages,
        ocr_engine="paddleocr" if settings.ocr_engine == "paddle" else str(info.get("engine", "")),
        signature_marks=signature_marks,
    )
    return ExtractionResult(report=report, pages=tuple(pages))
