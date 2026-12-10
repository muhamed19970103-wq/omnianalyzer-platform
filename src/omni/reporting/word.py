"""Word export with Arabic right-to-left layout.

Word shapes Arabic itself, so the text goes in unshaped and the document
declares the direction instead: every paragraph carries ``w:bidi``, every run
carries ``w:rtl``, and tables carry ``w:bidiVisual`` so the first column reads
as the rightmost one. Numbers stay left-to-right inside their cell.
"""

from __future__ import annotations

from collections.abc import Sequence
from decimal import Decimal
from pathlib import Path
from typing import Any, Final, NamedTuple

from docx import Document
from docx.document import Document as DocxDocument
from docx.enum.section import WD_ORIENT, WD_SECTION
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Emu, Inches, Pt
from docx.text.paragraph import Paragraph
from docx.text.run import Run

from omni.branding.money import is_money, number_text
from omni.reporting import design
from omni.reporting.model import (
    Figure,
    FormulaCell,
    NumberCell,
    Report,
    ReportError,
    Table,
    column_letter,
)
from omni.reporting.provenance import ProvenanceRef

__all__ = ["to_docx"]

ARABIC_FONT = "Noto Naskh Arabic"
#: الورق اللي التقرير بيتطبع عليه: A4، وهامش ٢ سم من كل ناحية.
PAGE_WIDTH = Cm(21.0)
PAGE_HEIGHT = Cm(29.7)
PAGE_MARGIN = Cm(2.0)
#: The design's own type sizes, in points: the same tokens the screen and the
#: HTML report use, converted at 96 px to the inch so a printed page matches.
BODY_SIZE = Pt(design.points("base"))
HEADING_SIZE = Pt(design.points("md"))
TITLE_SIZE = Pt(design.points("title"))
#: The sources line under the appendix: the design's smallest type, on paper.
NOTE_SIZE = Pt(design.points("xs"))


def _set_bidi(paragraph: Paragraph) -> None:
    """Mark a paragraph as right-to-left."""
    properties = paragraph._p.get_or_add_pPr()
    properties.append(OxmlElement("w:bidi"))


def _ref_words(ref: object) -> str:
    """اسم المصدر، ورقم الصفحة لو المرجع على صفحة — مش «pNone» لما مفيش صفحة."""
    page = getattr(ref, "page", None)
    source_id = getattr(ref, "source_id", "")
    return f"{source_id} p{page}" if page is not None else str(source_id)


#: الوحدات اللي الرقم جنبها فلوس: خانتان عشريتان زي باقي البرنامج.
MONEY_UNITS: Final[frozenset[str]] = frozenset(
    {
        "جنيه",
        "ريال",
        "دولار",
        "درهم",
        "دينار",
        "يورو",
        "ج.م",
        "ر.س",
        "EGP",
        "SAR",
        "USD",
        "AED",
        "EUR",
    }
)


#: كلمات في اسم العمود بتقول إن الرقم فلوس، حتى لو الخانة ملهاش وحدة.
MONEY_WORDS: Final[tuple[str, ...]] = (
    "مبلغ",
    "مبالغ",
    "سعر",
    "قيمة",
    "إجمالي",
    "اجمالي",
    "تكلفة",
    "رصيد",
    "مدين",
    "دائن",
    "صافي",
    "خصم",
    "ضريبة",
    "amount",
    "price",
    "total",
    "cost",
    "debit",
    "credit",
    "balance",
    "vat",
    "tax",
)


def _is_money(unit: str, column: str = "") -> bool:
    """الرقم فلوس؟ القاعدة في `omni.branding.money`، وده الاسم القديم."""
    return is_money(unit, column)


def _number_text(value: Any, unit: str = "", column: str = "") -> str:
    """رقم في التقرير: فاصلة آلاف دايماً، والدقة على حسب الوحدة.

    الفلوس بخانتين، وأي وحدة تانية بدقتها (لحد ست خانات) مع حذف الأصفار
    الزايدة من الآخر: 0.003785412 تظهر 0.003785، مش 0.00.
    """
    return number_text(value, unit, column)


def _set_rtl(run: Run, *, arabic: bool = True) -> None:
    """Mark a run as right-to-left, in the complex-script font."""
    run.font.rtl = arabic
    fonts = run._element.get_or_add_rPr().get_or_add_rFonts()
    fonts.set(qn("w:cs"), ARABIC_FONT)


def _hyperlink(paragraph: Paragraph, url: str, text: str) -> None:
    """Add a real clickable link, so the source is one click from the figure."""
    relationship = paragraph.part.relate_to(
        url,
        "http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink",
        is_external=True,
    )
    link = OxmlElement("w:hyperlink")
    link.set(qn("r:id"), relationship)
    run = OxmlElement("w:r")
    properties = OxmlElement("w:rPr")
    color = OxmlElement("w:color")
    color.set(qn("w:val"), "1155CC")
    underline = OxmlElement("w:u")
    underline.set(qn("w:val"), "single")
    properties.append(color)
    properties.append(underline)
    run.append(properties)
    body = OxmlElement("w:t")
    body.text = text
    run.append(body)
    link.append(run)
    paragraph._p.append(link)


def _field(paragraph: Paragraph, instruction: str, placeholder: str = "1") -> None:
    """A live field in the page, such as the page number.

    The number is not written by this exporter: Word and the PDF converter fill
    ``PAGE`` and ``NUMPAGES`` when the document is opened or printed, so a report
    that grows to forty pages says "of 40" without being rebuilt.
    """
    field_element = OxmlElement("w:fldSimple")
    field_element.set(qn("w:instr"), instruction)
    run = OxmlElement("w:r")
    properties = OxmlElement("w:rPr")
    fonts = OxmlElement("w:rFonts")
    fonts.set(qn("w:ascii"), "Consolas")
    fonts.set(qn("w:hAnsi"), "Consolas")
    properties.append(fonts)
    size = OxmlElement("w:sz")
    size.set(qn("w:val"), str(int(NOTE_SIZE.pt * 2)))
    properties.append(size)
    run.append(properties)
    body = OxmlElement("w:t")
    body.text = placeholder
    run.append(body)
    field_element.append(run)
    paragraph._p.append(field_element)


def _isolated_field(paragraph: Paragraph, instruction: str) -> None:
    """A page number the bidi pass leaves alone."""
    paragraph.add_run("\u2066")
    _field(paragraph, instruction)
    paragraph.add_run("\u2069")


def _header_and_footer(document: DocxDocument, report: Report, lang: str) -> None:
    """Who the report is for on top of every page, and its date and page number below."""
    section = document.sections[0]
    title = report.title_ar if lang == "ar" else report.title_en
    client = report.client_ar if lang == "ar" else report.client_en
    head = section.header.paragraphs[0]
    head.text = ""
    _set_bidi(head)
    run = head.add_run(f"{client} · {title}" if client else title)
    run.font.name = ARABIC_FONT
    run.font.size = NOTE_SIZE
    _set_rtl(run)
    foot = section.footer.paragraphs[0]
    foot.text = ""
    # The footer belongs to the page, so it starts where the page starts: on the
    # right. The date and the page number stay left-to-right runs inside the
    # right-to-left line, so their hyphens and digits keep their order.
    _set_bidi(foot)
    foot.alignment = WD_ALIGN_PARAGRAPH.LEFT
    if report.stamp:
        stamp = foot.add_run(f"\u2066{report.stamp}\u2069 · ")
        stamp.font.name = "Consolas"
        stamp.font.size = NOTE_SIZE
        _set_rtl(stamp, arabic=False)
    label = foot.add_run("صفحة " if lang == "ar" else "Page ")
    label.font.name = ARABIC_FONT
    label.font.size = NOTE_SIZE
    _set_rtl(label, arabic=(lang == "ar"))
    # Each number sits in a left-to-right isolate: without it the bidi pass
    # treats the digits as neutral and moves them around the Arabic words.
    _isolated_field(foot, "PAGE")
    between = foot.add_run(" من " if lang == "ar" else " of ")
    between.font.name = ARABIC_FONT
    between.font.size = NOTE_SIZE
    _set_rtl(between, arabic=(lang == "ar"))
    _isolated_field(foot, "NUMPAGES")


def _paragraph(
    document: DocxDocument,
    text: str,
    *,
    bold: bool = False,
    size: Pt = BODY_SIZE,
    space_before: float = 0.0,
    space_after: float = 4.0,
) -> Paragraph:
    """A right-to-left paragraph in the body font, with its own air around it."""
    paragraph = document.add_paragraph()
    paragraph.paragraph_format.space_before = Pt(space_before)
    paragraph.paragraph_format.space_after = Pt(space_after)
    # عنوان في آخر صفحة وقسمه في اللي بعدها: القارئ بيقلب صفحة ويلاقي جدول بلا
    # عنوان. العنوان بيفضل مع اللي بعده.
    paragraph.paragraph_format.keep_with_next = bold and space_before >= HEADING_GAP
    _set_bidi(paragraph)
    # مفيش `jc="right"` هنا بقصد: الفقرة معلّمة bidi، فبدايتها على اليمين لوحدها.
    # و«right» مع bidi بتطلع في LibreOffice على الشمال، فالسطر بيبان مقلوب.
    run = paragraph.add_run(text)
    run.bold = bold
    run.font.size = size
    run.font.name = ARABIC_FONT
    _set_rtl(run)
    return paragraph


#: أصغر خط بيتكتب بيه جدول عريض قبل ما ياخد صفحة لوحده.
MIN_TABLE_SIZE = Pt(7.5)
#: حشوة الخانة من الجهتين + الخط: اللي الخانة محتاجاه قبل أي حرف.
CELL_PADDING = 11.0
#: أضيق عرض مسموح لعمود، مهما كان محتواه قصير.
MIN_COLUMN_WIDTH = 26.0
#: هامش أمان فوق التقدير: كلمة عربية واحدة أوسع من تقديري بتكسر عمود كامل.
CELL_SAFETY = 5.0
#: أقصى عرض لعمود المصدر: العنوان الطويل بيلفّ، مش بياخد نص الصفحة.
MAX_SOURCE_WIDTH = 120.0
#: عمود المفتاح + عمود واحد: أقل حاجة تنفع كمجموعة أعمدة.
KEY_AND_ONE = 2
#: المسافة اللي فوق العنوان، واللي بتفرّقه عن فقرة عادية.
HEADING_GAP = 10.0


def _ref_title(ref: object) -> str:
    """اسم المصدر اللي القارئ يشوفه: العنوان العربي، والـid لو مفيش عنوان."""
    return getattr(ref, "title", "") or getattr(ref, "source_id", "")


def _text_points(text: str, size: Pt) -> float:
    """عرض النص بالنقط، محسوب حرف حرف.

    مش مقياس خط حقيقي: تقدير أعلى من الحقيقي بقصد، لأن عمود طلع أوسع شوية
    شكله حلو، وعمود طلع أضيق شوية بيكسر رقم على سطرين وده اللي بنمنعه.
    """
    total = 0.0
    for character in text:
        if character == " ":
            total += 0.30
        elif character.isdigit() or character in ",.-+=%()/:":
            total += 0.62
        else:
            total += 0.63
    return total * size.pt


def _usable_width(document: DocxDocument) -> float:
    """العرض المتاح لجدول في الصفحة الحالية، بالنقط."""
    section = document.sections[-1]
    return section.page_width.pt - section.left_margin.pt - section.right_margin.pt


def _wide_page(document: DocxDocument) -> None:
    """صفحة بالعرض لجدول واحد عريض، واللي بعدها بيرجع لطوله."""
    section = document.add_section(WD_SECTION.NEW_PAGE)
    section.orientation = WD_ORIENT.LANDSCAPE
    section.page_width, section.page_height = section.page_height, section.page_width


def _narrow_page(document: DocxDocument) -> None:
    """الرجوع لصفحة بالطول بعد الجدول العريض."""
    section = document.add_section(WD_SECTION.NEW_PAGE)
    section.orientation = WD_ORIENT.PORTRAIT
    if section.page_width > section.page_height:
        section.page_width, section.page_height = section.page_height, section.page_width


class _Prepared(NamedTuple):
    """الجدول بعد ما اتحسب: النص، وأنهي خانات أرقام، والمعادلات، والمصادر."""

    headers: list[str]
    rows: list[list[str]]
    numbers: list[list[bool]]
    sources: list[str]
    refs: list[list[ProvenanceRef]]
    notes: list[str]
    has_source: bool


def _prepare(table: Table, lang: str) -> _Prepared:
    """حوّل الجدول لنص جاهز للطباعة: القيمة المحسوبة بدل المعادلة، والعنوان بدل الـid."""
    headers = list(table.headers_ar if lang == "ar" else table.headers_en)
    cited = {
        cell.ref.source_id
        for row in table.rows
        for cell in row
        if isinstance(cell, (NumberCell, FormulaCell))
    }
    one_source = len(cited) <= 1
    if not one_source:
        headers.append("المصدر" if lang == "ar" else "Source")
    values: dict[str, Decimal] = {}
    addresses: dict[str, str] = {}
    rows: list[list[str]] = []
    numbers: list[list[bool]] = []
    sources: list[str] = []
    row_refs: list[list[ProvenanceRef]] = []
    notes: list[str] = []
    for row_index, cells in enumerate(table.rows):
        line: list[str] = []
        kinds: list[bool] = []
        refs: list[ProvenanceRef] = []
        for column, cell in enumerate(cells):
            if isinstance(cell, NumberCell):
                values[cell.label_ar] = cell.value
                addresses[cell.label_ar] = f"{column_letter(column + 1)}{row_index + 2}"
                line.append(_number_text(cell.value, cell.unit, cell.note_ar))
                kinds.append(True)
            elif isinstance(cell, FormulaCell):
                # المعادلة بتتحسب هنا مرة واحدة، والورق بياخد الناتج.
                line.append(_number_text(cell.value_from(values), cell.unit, cell.note_ar))
                kinds.append(True)
                expression = cell.expression
                for name in cell.dependencies:
                    expression = expression.replace("{" + name + "}", addresses[name])
                notes.append(f"{cell.label_ar} = {expression}")
            else:
                line.append(str(cell))
                kinds.append(False)
                continue
            if all(item.source_id != cell.ref.source_id for item in refs):
                refs.append(cell.ref)
        title = "" if one_source else " · ".join(_ref_title(ref) for ref in refs)
        if not one_source:
            # الخانة الأخيرة في الهيدر اسمها «المصدر»، فلازم يكون ليها خانة في
            # كل صف، وإلا العروض بتتحسب على هيدر أطول من الصفوف.
            line.append(title)
            kinds.append(False)
        rows.append(line)
        numbers.append(kinds)
        row_refs.append(refs)
        sources.append(title)
    return _Prepared(headers, rows, numbers, sources, row_refs, notes, not one_source)


def _natural_widths(
    prepared: _Prepared, size: Pt, columns: Sequence[int] | None = None
) -> list[float]:
    """عرض كل عمود من محتواه: أوسع خانة فيه، هيدر أو قيمة."""
    chosen = list(columns) if columns is not None else list(range(len(prepared.headers)))
    widths = []
    for column in chosen:
        widest = _text_points(prepared.headers[column], size)
        for row in prepared.rows:
            widest = max(widest, _text_points(row[column], size))
        width = max(widest + CELL_PADDING + CELL_SAFETY, MIN_COLUMN_WIDTH)
        if prepared.has_source and column == len(prepared.headers) - 1:
            width = min(width, MAX_SOURCE_WIDTH)
        widths.append(width)
    return widths


def _fit(
    prepared: _Prepared, usable: float, sizes: Sequence[Pt], columns: Sequence[int] | None = None
) -> tuple[Pt, list[float]] | None:
    """أول حجم خط بيدخل بيه الجدول في العرض المتاح."""
    for size in sizes:
        widths = _natural_widths(prepared, size, columns)
        if sum(widths) <= usable:
            return size, widths
    return None


def _scaled(widths: Sequence[float], usable: float) -> list[float]:
    """وزّع العرض المتاح على الأعمدة بنسب محتواها."""
    total = sum(widths)
    if total <= 0:
        return list(widths)
    factor = usable / total
    return [width * factor for width in widths]


def _row_rules(row: Any, *, header_row: bool) -> None:
    """هيدر بيتكرر على كل صفحة، وصف مبيتقسّمش بين صفحتين."""
    properties = row._tr.get_or_add_trPr()
    if header_row:
        properties.append(OxmlElement("w:tblHeader"))
    properties.append(OxmlElement("w:cantSplit"))


def _no_wrap(cell: Any) -> None:
    """خانة رقمية ممنوع تكسر الرقم على سطرين."""
    properties = cell._tc.get_or_add_tcPr()
    properties.append(OxmlElement("w:noWrap"))


def _draw_grid(  # noqa: PLR0917 - a table needs its caption, its columns and its plan
    document: DocxDocument,
    prepared: _Prepared,
    columns: Sequence[int],
    size: Pt,
    widths: Sequence[float],
    caption: str,
) -> None:
    """ارسم جدول واحد بعروض محسوبة، وهيدر بيتكرر، وأرقام مبتتكسرش."""
    _paragraph(document, caption, bold=True, space_before=8.0, space_after=2.0)
    grid = document.add_table(rows=1, cols=len(columns))
    grid.style = "Table Grid"
    grid.autofit = False
    grid._tbl.tblPr.append(OxmlElement("w:bidiVisual"))
    layout = OxmlElement("w:tblLayout")
    layout.set(qn("w:type"), "fixed")
    grid._tbl.tblPr.append(layout)
    for position, width in enumerate(widths):
        grid.columns[position].width = Emu(int(width * 12700))
    header = grid.rows[0]
    _row_rules(header, header_row=True)
    for position, column in enumerate(columns):
        cell = header.cells[position]
        cell.width = Emu(int(widths[position] * 12700))
        paragraph = cell.paragraphs[0]
        _set_bidi(paragraph)
        run = paragraph.add_run(prepared.headers[column])
        run.bold = True
        run.font.size = size
        run.font.name = ARABIC_FONT
        _set_rtl(run)
    source_column = len(prepared.headers) - 1 if prepared.has_source else None
    for index, values in enumerate(prepared.rows):
        row = grid.add_row()
        _row_rules(row, header_row=False)
        for position, column in enumerate(columns):
            cell = row.cells[position]
            cell.width = Emu(int(widths[position] * 12700))
            paragraph = cell.paragraphs[0]
            if source_column is not None and column == source_column:
                paragraph.alignment = WD_ALIGN_PARAGRAPH.LEFT
                for order, ref in enumerate(prepared.refs[index]):
                    if order:
                        _hyperlink(paragraph, ref.href(), " · ")
                    _hyperlink(paragraph, ref.href(), _ref_title(ref))
                continue
            if prepared.numbers[index][column]:
                _no_wrap(cell)
                run = paragraph.add_run(values[column])
                run.font.name = "Consolas"
                run.font.size = size
                _set_rtl(run, arabic=False)
                paragraph.alignment = WD_ALIGN_PARAGRAPH.RIGHT
                continue
            _set_bidi(paragraph)
            run = paragraph.add_run(values[column])
            run.font.size = size
            run.font.name = ARABIC_FONT
            _set_rtl(run)


def _column_groups(prepared: _Prepared, usable: float) -> list[list[int]]:
    """لما حتى صفحة بالعرض مش كفاية: مجموعات أعمدة، وعمود المفتاح بيتكرر."""
    groups: list[list[int]] = []
    current = [0]
    for column in range(1, len(prepared.headers)):
        trial = [*current, column]
        needed = sum(_natural_widths(prepared, MIN_TABLE_SIZE, trial))
        if len(trial) == KEY_AND_ONE or needed <= usable:
            current = trial
            continue
        groups.append(current)
        current = [0, column]
    groups.append(current)
    return groups


def _write_table(document: DocxDocument, table: Table, lang: str) -> None:
    """جدول التقرير: العرض من المحتوى، والرقم على سطر واحد، والهيدر بيتكرر."""
    prepared = _prepare(table, lang)
    caption = table.caption_ar if lang == "ar" else table.caption_en
    usable = _usable_width(document)
    fit = _fit(prepared, usable, (BODY_SIZE, MIN_TABLE_SIZE))
    on_wide_page = False
    if fit is None:
        _wide_page(document)
        on_wide_page = True
        usable = _usable_width(document)
        fit = _fit(prepared, usable, (MIN_TABLE_SIZE,))
    if fit is not None:
        size, widths = fit
        _draw_grid(
            document,
            prepared,
            list(range(len(prepared.headers))),
            size,
            _scaled(widths, usable),
            caption,
        )
        _formula_notes(document, prepared, lang)
        if on_wide_page:
            _narrow_page(document)
        return
    # لسه أوسع من أي صفحة: الأعمدة بتتقسم مجموعات، وأول عمود بيتكرر في كل واحدة.
    groups = _column_groups(prepared, usable)
    total = len(groups)
    for position, columns in enumerate(groups, start=1):
        widths = _natural_widths(prepared, MIN_TABLE_SIZE, columns)
        part = (
            f"{caption} ({position} من {total})"
            if lang == "ar"
            else f"{caption} ({position} of {total})"
        )
        _draw_grid(document, prepared, columns, MIN_TABLE_SIZE, _scaled(widths, usable), part)
    _formula_notes(document, prepared, lang)
    if on_wide_page:
        _narrow_page(document)


def _formula_notes(document: DocxDocument, prepared: _Prepared, lang: str) -> None:
    """المعادلات كحاشية صغيرة تحت الجدول: الورق بياخد الناتج، والقاعدة بتتشرح."""
    for note in prepared.notes:
        _paragraph(
            document,
            ("المعادلة: " if lang == "ar" else "Formula: ") + note,
            size=NOTE_SIZE,
            space_before=0.0,
            space_after=2.0,
        )


def to_docx(report: Report, path: str | Path, *, lang: str = "ar") -> Path:
    """Write the report to a Word document."""
    if lang not in ("ar", "en"):
        raise ReportError(f"lang must be 'ar' or 'en', not {lang!r}")
    document = Document()
    for section in document.sections:
        section.page_width = PAGE_WIDTH
        section.page_height = PAGE_HEIGHT
        section.left_margin = PAGE_MARGIN
        section.right_margin = PAGE_MARGIN
        section.top_margin = PAGE_MARGIN
        section.bottom_margin = PAGE_MARGIN
    _header_and_footer(document, report, lang)
    style = document.styles["Normal"]
    style.font.name = ARABIC_FONT
    style.font.size = BODY_SIZE
    fonts = style.element.get_or_add_rPr().get_or_add_rFonts()
    fonts.set(qn("w:cs"), ARABIC_FONT)
    # العنوان مكتوب في الهيدر على كل صفحة، فمش بيتكتب تاني أول سطر في المتن:
    # الورقة كانت بتبدأ بعنوانين ورا بعض.
    for section in report.sections:
        _paragraph(
            document,
            section.heading_ar if lang == "ar" else section.heading_en,
            bold=True,
            size=HEADING_SIZE,
            space_before=10.0,
            space_after=4.0,
        )
        for block in section.blocks:
            if isinstance(block, Table):
                _write_table(document, block, lang)
            elif isinstance(block, Figure):
                if block.image_path and Path(block.image_path).exists():
                    document.add_picture(block.image_path, width=Inches(6.0))
                    _paragraph(
                        document,
                        block.caption_ar if lang == "ar" else block.caption_en,
                    )
                else:
                    _paragraph(document, f"[chart {block.chart_id}] {block.spec_path}")
            else:
                _paragraph(document, block.text_ar if lang == "ar" else block.text_en)
    _paragraph(
        document, "ملحق المصادر" if lang == "ar" else "Sources", bold=True, size=HEADING_SIZE
    )
    for source in report.sources():
        line = document.add_paragraph()
        line.alignment = WD_ALIGN_PARAGRAPH.LEFT
        # اسم المصدر لينك: العمود اللي كان بيحمل اللينك اتشال لما القسم كله
        # بيشاور على ملف واحد، فلازم يفضل مكان تروح منه للملف.
        _hyperlink(line, source.href(), _ref_title(source))
        run = line.add_run(f" | {source.source_id} | {source.path} | sha256 {source.sha256}")
        run.font.name = "Consolas"
        run.font.size = NOTE_SIZE
        _set_rtl(run, arabic=False)
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    document.save(str(target))
    return target
