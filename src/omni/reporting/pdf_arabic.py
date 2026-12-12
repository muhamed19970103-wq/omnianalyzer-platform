"""A PDF written here, with no external converter.

The other PDF path converts a Word document through LibreOffice. That is fine
on a machine that has LibreOffice and impossible on one that does not, which is
most machines the product is installed on: a reader who asked for a PDF should
not have to install a second office suite first. This module draws the report
itself with ReportLab.

Arabic needs two things ReportLab does not do on its own: joining the letters
and laying the line out right to left. Both are done per line with
``arabic-reshaper`` and ``python-bidi``, and the result is drawn as it comes.

**A limit worth knowing, and written down rather than discovered later:** the
text layer of the finished PDF carries the *shaped* forms, so copying or
searching Arabic inside the PDF does not find the original letters. Latin text
and digits copy normally. The page looks right and prints right; it is not a
searchable Arabic document. Choosing this path was a deliberate trade: the
product has to run on a Windows machine with nothing installed on it.

Long tokens are broken at ``/`` and nowhere else. A path cut in the middle of a
word reads as a broken report to the accountant holding it, and a long word is
better than a broken one.
"""

from __future__ import annotations

import time
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

import arabic_reshaper
from bidi.algorithm import get_display
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas as canvas_module
from reportlab.platypus import (
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from omni.branding.money import is_money
from omni.reporting.numbers import money_column_places, report_number

__all__ = [
    "PdfReportResult",
    "ReportColumn",
    "display",
    "wrap_display",
    "write_arabic_pdf",
    "write_arabic_report",
]

#: Where the product's Arabic faces live, beside the interface that uses them.
FONT_DIR = Path(__file__).resolve().parents[1] / "ui" / "fonts"
REGULAR = "OmniArabic"
BOLD = "OmniArabicBold"

#: A report shorter than this does not get a contents page: the index would take
#: the space the report needs, and a two-page report reads faster than its index.
TOC_MINIMUM_PAGES = 4

#: How many times the contents page may be re-measured before it is left out.
#: The numbers move the pagination, which moves the numbers.
TOC_ATTEMPTS = 4

#: The grid the report is drawn on, in points, with the page margins already
#: taken off. Twelve columns is the width every report table is fitted to.
PAGE_MARGIN_MM = 15
BODY_SIZE = 7.5
HEAD_SIZE = 8.0
TITLE_SIZE = 16.0
LEADING_FACTOR = 1.35


@dataclass(frozen=True, slots=True)
class ReportColumn:
    """One column: what it is called, how wide it is, and where its text sits."""

    title: str
    width_mm: float


@dataclass(frozen=True, slots=True)
class PdfReportResult:
    """What was written, and the numbers a caller can check it by."""

    path: Path
    bytes: int
    pages: int
    rows: int
    seconds: float


def _register_fonts() -> None:
    """Register the two faces once per process."""
    if REGULAR in pdfmetrics.getRegisteredFontNames():
        return
    pdfmetrics.registerFont(TTFont(REGULAR, str(FONT_DIR / "IBMPlexSansArabic-Regular.ttf")))
    pdfmetrics.registerFont(TTFont(BOLD, str(FONT_DIR / "IBMPlexSansArabic-SemiBold.ttf")))


def display(text: str) -> str:
    """The shaped, right-to-left form of a line, ready to be drawn."""
    return get_display(arabic_reshaper.reshape(str(text)), base_dir="R")


def _fits(text: str, width: float, font: str, size: float) -> bool:
    return pdfmetrics.stringWidth(text, font, size) <= width


def _break_at_slash(token: str) -> list[str]:
    """Split one long token at its slashes, keeping each slash with its part.

    Nothing is cut inside a part: ``src/omni/extract/pdf.py`` becomes
    ``src/omni/`` + ``extract/`` + ``pdf.py`` and never ``src/omni/extr`` +
    ``act/pdf.py``.
    """
    parts: list[str] = []
    current = ""
    for character in token:
        current += character
        if character == "/":
            parts.append(current)
            current = ""
    if current:
        parts.append(current)
    return parts


def wrap_display(
    text: str, width: float, *, font: str = REGULAR, size: float = BODY_SIZE
) -> list[str]:
    """The lines a cell's text takes at ``width``, shaped for drawing.

    Words are kept whole. A token that cannot fit on a line by itself is broken
    at its slashes; a token with no slash is left long and overflows rather than
    being cut in the middle.
    """
    words = str(text).split()
    lines: list[str] = []
    current = ""
    for word in words:
        candidate = f"{current} {word}".strip()
        if _fits(display(candidate), width, font, size):
            current = candidate
            continue
        if current:
            lines.append(current)
            current = ""
        if _fits(display(word), width, font, size):
            current = word
            continue
        # Too long for a line of its own: break it at slashes, never inside a part.
        chunk = ""
        for part in _break_at_slash(word):
            candidate = chunk + part
            if chunk and not _fits(display(candidate), width, font, size):
                lines.append(chunk)
                chunk = part
            else:
                chunk = candidate
        current = chunk
    if current:
        lines.append(current)
    return lines


def _cell(
    text: str, width: float, *, font: str, size: float, leading: float, rtl: bool = True
) -> Paragraph:
    """A table cell whose lines were wrapped here, not by ReportLab.

    ``rtl=False`` for a figure: `display()` reverses a left-to-right number
    («-3,250.25» becomes «3,250.25-»), and the number is already in reading order.
    """
    lines = wrap_display(text, width, font=font, size=size) or [""]
    shaped = [display(line) for line in lines] if rtl else lines
    body = "<br/>".join(line.replace("&", "&amp;").replace("<", "&lt;") for line in shaped)
    style = ParagraphStyle(
        f"cell-{font}-{size}", fontName=font, fontSize=size, leading=leading, alignment=2
    )
    return Paragraph(body, style)


def _number_pages() -> type:
    """A canvas that writes "صفحة n من m" once the total is known."""

    class NumberedCanvas(canvas_module.Canvas):
        def __init__(self, *args: object, **kwargs: object) -> None:
            super().__init__(*args, **kwargs)
            self._saved: list[dict[str, object]] = []

        def showPage(self) -> None:  # noqa: N802 - ReportLab's own spelling
            self._saved.append(dict(self.__dict__))
            self._startPage()

        def save(self) -> None:
            total = len(self._saved)
            for state in self._saved:
                self.__dict__.update(state)
                self._stamp(total)
                super().showPage()
            super().save()

        def _stamp(self, total: int) -> None:
            self.setFont(REGULAR, 7.5)
            self.setFillColor(colors.HexColor("#5b6572"))
            label = display(f"صفحة {self._pageNumber} من {total}")
            self.drawRightString(A4[0] - PAGE_MARGIN_MM * mm, 10 * mm, label)

    return NumberedCanvas


def write_arabic_pdf(
    path: str | Path,
    *,
    title: str,
    columns: Sequence[ReportColumn],
    rows: Iterable[Sequence[str]],
    intro: str = "",
    footer: str = "",
) -> PdfReportResult:
    """Write one report as a PDF and say how long it took and what came out."""
    _register_fonts()
    started = time.perf_counter()
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    body_rows = [list(row) for row in rows]

    content_width = A4[0] - 2 * PAGE_MARGIN_MM * mm
    declared = sum(column.width_mm for column in columns) * mm
    if declared > content_width + 0.5:
        raise ValueError(f"columns ask for {declared:.0f}pt of a {content_width:.0f}pt page")
    widths = [column.width_mm * mm for column in columns]
    widths[-1] += content_width - declared

    head_style = ParagraphStyle("head", fontName=BOLD, fontSize=HEAD_SIZE, leading=11, alignment=2)
    title_style = ParagraphStyle(
        "title", fontName=BOLD, fontSize=TITLE_SIZE, leading=22, alignment=2
    )
    prose_style = ParagraphStyle("prose", fontName=REGULAR, fontSize=9, leading=14, alignment=2)

    # An Arabic table reads right to left: the first column is the rightmost.
    header = [Paragraph(display(column.title), head_style) for column in reversed(list(columns))]
    data = [header]
    for row in body_rows:
        cells = list(row) + [""] * (len(columns) - len(row))
        data.append(
            [
                _cell(
                    cells[index],
                    widths[index],
                    font=REGULAR,
                    size=BODY_SIZE,
                    leading=BODY_SIZE * LEADING_FACTOR,
                )
                for index in reversed(range(len(columns)))
            ]
        )

    table = Table(data, colWidths=list(reversed(widths)), repeatRows=1, hAlign="RIGHT")
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e8eef7")),
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#9aa7b8")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (-1, -1), 2.5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5),
                ("LEFTPADDING", (0, 0), (-1, -1), 3),
                ("RIGHTPADDING", (0, 0), (-1, -1), 3),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f7f9fc")]),
            ]
        )
    )

    story: list[object] = [Paragraph(display(title), title_style), Spacer(1, 4 * mm)]
    if intro:
        story.extend([Paragraph(display(intro), prose_style), Spacer(1, 4 * mm)])
    story.append(table)
    if footer:
        story.extend([Spacer(1, 5 * mm), Paragraph(display(footer), prose_style)])

    document = SimpleDocTemplate(
        str(target),
        pagesize=A4,
        rightMargin=PAGE_MARGIN_MM * mm,
        leftMargin=PAGE_MARGIN_MM * mm,
        topMargin=PAGE_MARGIN_MM * mm,
        bottomMargin=PAGE_MARGIN_MM * mm,
        title=title,
    )
    document.build(story, canvasmaker=_number_pages())
    return PdfReportResult(
        path=target,
        bytes=target.stat().st_size,
        pages=document.page,
        rows=len(body_rows),
        seconds=time.perf_counter() - started,
    )


def _joined(text: str) -> str:
    """The letters joined, as the PDF's own text layer holds them."""
    return arabic_reshaper.reshape(str(text))


def _letters(text: str) -> str:
    """The Arabic letters of a line, joined and with nothing else kept."""
    return "".join(
        character
        for character in _joined(text)
        if not character.isdigit() and not character.isspace() and character not in ":—،"
    )


def _digits(text: str) -> str:
    return "".join(character for character in str(text) if character.isdigit())


def _toc_pages(path: Path) -> int:
    """How many contents pages open the file.

    The index lists every heading, so a search that starts on page one finds
    each heading there and reports page 1 for all of them. The index is skipped
    for that reason, and its own page count is what is skipped.
    """
    import pymupdf  # noqa: PLC0415 - a reading dependency, like the Word path

    needle = "".join(_joined("الفهرس").split())
    document = pymupdf.open(str(path))
    count = 0
    for page in document:
        if needle and needle in "".join(page.get_text().split()):
            count += 1
        else:
            break
    document.close()
    return count


def _heading_pages(path: Path, headings: Sequence[str], skip: int) -> dict[str, int]:
    """The page each heading actually starts on, read back off the paper.

    The text layer holds a digit run in the other order from the letters beside
    it, so the digits are matched in either order and the search moves forward
    from the previous heading: two headings that share a first word still land
    on their own pages.
    """
    import pymupdf  # noqa: PLC0415 - a reading dependency, like the Word path

    document = pymupdf.open(str(path))
    pages = ["".join(page.get_text().split()) for page in document]
    document.close()
    found: dict[str, int] = {}
    cursor = max(skip, 0)
    for heading in headings:
        letters = _letters(heading)
        digits = _digits(heading)
        for index in range(cursor, len(pages)):
            page = pages[index]
            if not letters or letters not in page:
                continue
            if digits and digits not in page and digits[::-1] not in page:
                continue
            found[heading] = index + 1
            cursor = index
            break
    return found


def _column_places(rows: Sequence[Sequence[object]], columns: int) -> list[int | None]:
    """خانات كل عمود، بنفس قاعدة الورد وHTML: صيغة واحدة لخانات العمود.

    كل خانة كانت بتتنسّق لوحدها، فجدول ض.ق.م كان بيطلع في الـPDF
    «1,250,000 / 1,249,875.50 / 0» وفي الورد «1,250,000.00 / 1,249,875.50 / 0.00».
    """
    places: list[int | None] = []
    for index in range(columns):
        cells = [row[index] for row in rows if index < len(row)]
        numbers = [
            number
            for number in (getattr(cell, "value", None) for cell in cells)
            if isinstance(number, (int, float, Decimal))
        ]
        if not numbers:
            places.append(None)
            continue
        kinds = {
            is_money(str(getattr(cell, "unit", "") or ""), str(getattr(cell, "note_ar", "") or ""))
            for cell in cells
            if getattr(cell, "value", None) is not None
        }
        if len(kinds) > 1:
            places.append(None)
            continue
        unit = next(
            (str(getattr(cell, "unit", "") or "") for cell in cells if getattr(cell, "unit", None)),
            "",
        )
        places.append(money_column_places(numbers, money=kinds.pop(), unit=unit))
    return places


def _format_cell(value: object, places: int | None = None) -> str:
    """A table cell as text: the figure alone, formatted like the printed page.

    الخانة كانت بتطبع ``f"{label} {number} {unit}"``: اسم الخانة الداخلي
    («a1»، «مبلغ») مطبوع جوه القيمة، والرقم خام بلا فواصل آلاف وبلا خانتين
    وبلا أقواس للسالب — «a1 1000.5 جنيه» بدل «1,000.50». الفرع ده هو اللي
    بيشتغل على جهاز مفيهوش LibreOffice، يعني جهاز محمد.
    """
    number = getattr(value, "value", None)
    if number is None:
        return str(value)
    if not isinstance(number, (int, float, Decimal)):
        return str(number)
    # الرقم بيتكتب زي ما هو، بلا أي حرف تحكم: `report_number` بترجّع الأرقام
    # بترتيب LTR صح، والسالبة والفاصلة والأقواس كلهم ASCII. الحل مش علامة اتجاه
    # (الخط مالوش شكل ليها فبتطلع مربع فاضي) — الحل إن الخانة الرقمية ما تعديش
    # على `display()` أصلاً.
    return report_number(number, str(getattr(value, "unit", "") or ""), places=places)


def _styles() -> dict[str, ParagraphStyle]:
    """The five styles a report is drawn with."""
    return {
        "title": ParagraphStyle("rt", fontName=BOLD, fontSize=TITLE_SIZE, leading=22, alignment=2),
        "head": ParagraphStyle("rh", fontName=BOLD, fontSize=11, leading=16, alignment=2),
        "prose": ParagraphStyle("rp", fontName=REGULAR, fontSize=9, leading=14, alignment=2),
        "caption": ParagraphStyle("rc", fontName=REGULAR, fontSize=8, leading=12, alignment=2),
    }


def _contents(entries: Sequence[tuple[str, int]], style: ParagraphStyle) -> list[object]:
    """The index page: every heading with the page it lands on."""
    story: list[object] = [
        Paragraph(display("الفهرس"), style),
        Spacer(1, 4 * mm),
    ]
    for heading, page in entries:
        story.append(Paragraph(display(f"{heading} — صفحة {page}"), style))
        story.append(Spacer(1, 2 * mm))
    story.append(PageBreak())
    return story


def _story(
    report: object,
    lang: str,
    entries: Sequence[tuple[str, int]] | None,
    styles: dict[str, ParagraphStyle],
    content_width: float,
) -> list[object]:
    """Everything the report prints, in the order it prints it."""
    arabic = lang == "ar"
    title = report.title_ar if arabic else report.title_en  # type: ignore[attr-defined]
    story: list[object] = [Paragraph(display(title), styles["title"])]
    client = getattr(report, "client_ar", "") if arabic else ""
    if client:
        story.extend([Spacer(1, 2 * mm), Paragraph(display(str(client)), styles["prose"])])
    story.append(Spacer(1, 6 * mm))
    if entries:
        story.extend(_contents(entries, styles["prose"]))

    for section in report.sections:  # type: ignore[attr-defined]
        if section.break_before:
            story.append(PageBreak())
        heading = section.heading_ar if arabic else section.heading_en
        story.extend([Paragraph(display(heading), styles["head"]), Spacer(1, 3 * mm)])
        for block in section.blocks:
            kind = type(block).__name__
            if kind == "Paragraph":
                text = block.text_ar if arabic else block.text_en
                story.extend([Paragraph(display(text), styles["prose"]), Spacer(1, 3 * mm)])
            elif kind == "Table":
                headers = block.headers_ar if arabic else block.headers_en
                caption = block.caption_ar if arabic else block.caption_en
                story.extend(_report_table(block, headers, caption, content_width))
            elif kind == "Figure":
                caption = block.caption_ar if arabic else block.caption_en
                image = getattr(block, "image_path", None)
                story.append(Paragraph(display(caption), styles["caption"]))
                if image and Path(image).exists():
                    from reportlab.platypus import Image  # noqa: PLC0415 - drawing dependency

                    story.append(
                        Image(str(image), width=content_width, height=content_width * 0.45)
                    )
                else:
                    story.append(Paragraph(display(f"[{block.chart_id}]"), styles["caption"]))
                story.append(Spacer(1, 3 * mm))

    sources = report.sources()  # type: ignore[attr-defined]
    if sources:
        appendix = "الملحق: المصادر" if arabic else "Appendix: sources"
        story.extend([PageBreak(), Paragraph(display(appendix), styles["head"]), Spacer(1, 3 * mm)])
        for ref in sources:
            line = f"{ref.path} — صفحة {ref.page}" if ref.page else str(ref.path)
            story.append(Paragraph(display(line), styles["prose"]))
    return story


def write_arabic_report(report: object, path: str | Path, *, lang: str = "ar") -> PdfReportResult:
    """Write a whole report: title, contents, sections in order, and the sources.

    The contents page is measured, not guessed: the report is drawn once, the
    page each heading landed on is read back off the paper, and the index is
    written with those numbers. A report that never settles loses its index
    rather than carrying numbers that point at the wrong page.
    """
    _register_fonts()
    started = time.perf_counter()
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    content_width = A4[0] - 2 * PAGE_MARGIN_MM * mm
    styles = _styles()
    arabic = lang == "ar"
    headings = [
        section.heading_ar if arabic else section.heading_en
        for section in report.sections  # type: ignore[attr-defined]
    ]
    if report.sources():  # type: ignore[attr-defined]
        headings.append("الملحق: المصادر" if arabic else "Appendix: sources")

    def render(entries: Sequence[tuple[str, int]] | None) -> int:
        story = _story(report, lang, entries, styles, content_width)
        document = SimpleDocTemplate(
            str(target),
            pagesize=A4,
            rightMargin=PAGE_MARGIN_MM * mm,
            leftMargin=PAGE_MARGIN_MM * mm,
            topMargin=PAGE_MARGIN_MM * mm,
            bottomMargin=PAGE_MARGIN_MM * mm,
            title=str(report.title_ar if arabic else report.title_en),  # type: ignore[attr-defined]
        )
        document.build(story, canvasmaker=_number_pages())
        return document.page

    pages = render(None)
    entries: list[tuple[str, int]] | None = None
    if pages >= TOC_MINIMUM_PAGES:
        for _ in range(TOC_ATTEMPTS):
            measured = _heading_pages(target, headings, skip=_toc_pages(target))
            if len(measured) < len(headings):
                entries = None
                pages = render(None)
                break
            candidate = [(heading, measured.get(heading, 1)) for heading in headings]
            if candidate == entries:
                break
            entries = candidate
            pages = render(entries)
    return PdfReportResult(
        path=target,
        bytes=target.stat().st_size,
        pages=pages,
        rows=sum(len(section.blocks) for section in report.sections),  # type: ignore[attr-defined]
        seconds=time.perf_counter() - started,
    )


def _report_table(
    block: object, headers: Sequence[str], caption: str, content_width: float
) -> list[object]:
    """One report table, right to left, with the same header rule as the rest."""
    columns = len(headers)
    width = max(content_width / max(columns, 1), 18 * mm)
    head_style = ParagraphStyle("th", fontName=BOLD, fontSize=HEAD_SIZE, leading=11, alignment=2)
    rows = getattr(block, "rows", ())
    data: list[list[object]] = [
        [Paragraph(display(title), head_style) for title in reversed(headers)]
    ]
    places = _column_places(rows, columns)
    for row in rows:
        cells = [
            _format_cell(value, places[index] if index < len(places) else None)
            for index, value in enumerate(row)
        ]
        figures = [
            isinstance(getattr(value, "value", None), (int, float, Decimal)) for value in row
        ]
        cells += [""] * (columns - len(cells))
        data.append(
            [
                _cell(
                    cells[index],
                    width,
                    font=REGULAR,
                    size=BODY_SIZE,
                    leading=BODY_SIZE * LEADING_FACTOR,
                    rtl=not (index < len(figures) and figures[index]),
                )
                for index in reversed(range(columns))
            ]
        )
    table = Table(data, colWidths=[width] * columns, repeatRows=1, hAlign="RIGHT")
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e8eef7")),
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#9aa7b8")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (-1, -1), 2.5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5),
            ]
        )
    )
    story: list[object] = []
    if caption:
        story.append(Paragraph(display(caption), head_style))
    story.extend([table, Spacer(1, 4 * mm)])
    return story
