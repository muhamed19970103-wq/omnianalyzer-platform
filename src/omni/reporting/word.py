"""Word export with Arabic right-to-left layout.

Word shapes Arabic itself, so the text goes in unshaped and the document
declares the direction instead: every paragraph carries ``w:bidi``, every run
carries ``w:rtl``, and tables carry ``w:bidiVisual`` so the first column reads
as the rightmost one. Numbers stay left-to-right inside their cell.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from decimal import Decimal
from pathlib import Path
from typing import Any, Final, NamedTuple, cast

from docx import Document
from docx.document import Document as DocxDocument
from docx.enum.section import WD_ORIENT, WD_SECTION
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Emu, Inches, Length, Pt
from docx.text.paragraph import Paragraph
from docx.text.run import Run

from omni.branding.money import is_money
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
from omni.reporting.model import Paragraph as TextBlock
from omni.reporting.numbers import money_column_places, report_number
from omni.reporting.provenance import ProvenanceRef

__all__ = ["to_docx"]


def _points(length: Length | None) -> float:
    """طول القسم بالنقط. القسم اللي لسه ما اتقراش بيجيب None، وده صفر نقطة."""
    return 0.0 if length is None else float(length.pt)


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
#: عنوان ملحق المصادر. الفهرس بيدوّر عليه زي أي عنوان قسم، فمكتوب في مكان واحد.
APPENDIX_HEADING = {"ar": "ملحق المصادر", "en": "Sources"}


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


def _number_text(value: Any, unit: str = "", column: str = "", *, places: int | None = None) -> str:
    """رقم في التقرير: فاصلة آلاف دايماً، والدقة على حسب الوحدة، والسالب بين قوسين.

    الفلوس بخانتين، وأي وحدة تانية بدقتها (لحد ست خانات) مع حذف الأصفار
    الزايدة من آخرها: 0.003785412 تظهر 0.003785، مش 0.00. و``places`` بيقفل
    العمود كله على عدد خانات واحد.
    """
    return report_number(value, unit, column, places=places)


def _places_by_column(
    table: Table, drawn: Sequence[Sequence[_DrawnCell]], columns: int
) -> list[int | None]:
    """صيغة كل عمود: عدد خانات واحد لو خاناته من نوع واحد.

    عمود بيخلط فلوس بعدد (جدول مؤشرات: «المجموع 1,500.00» جنب «عدد القيم 5»)
    مفيش خانات واحدة تنفع لكل خاناته، فبيرجع للقاعدة لكل قيمة زي الأول.
    """
    places: list[int | None] = []
    for column in range(columns):
        numbers = _numbers_in_column(drawn, column)
        if not numbers:
            places.append(None)
            continue
        measured: list[NumberCell | FormulaCell] = []
        for row in table.rows:
            if column >= len(row):
                continue
            cell = row[column]
            if isinstance(cell, (NumberCell, FormulaCell)):
                measured.append(cell)
        kinds = {is_money(cell.unit, cell.note_ar) for cell in measured}
        if len(kinds) > 1:
            places.append(None)
            continue
        unit = next((cell.unit for cell in measured if cell.unit), "")
        places.append(money_column_places(numbers, money=kinds.pop(), unit=unit))
    return places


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
    _write_footer(section.footer, report, lang)
    # أول صفحة بتحمل العنوان في المتن، فمش محتاجة تكراره في الهيدر: العنوان كان
    # بيطلع مرتين ورا بعض في أول الورقة. التذييل بيفضل على كل صفحة، ومن غير
    # النسخة دي أول صفحة كانت هتطلع بلا تاريخ ولا رقم.
    if title:
        section.different_first_page_header_footer = True
        _write_footer(section.first_page_footer, report, lang)


def _write_footer(foot: Any, report: Report, lang: str) -> None:
    """التاريخ على ناحية ورقم الصفحة على الناحية التانية.

    في فقرتين: فقرة RTL بمحاذاة شمال بتقع على يمين الصفحة في LibreOffice، وفقرة
    LTR بمحاذاة شمال بتقع على شمالها. سطر واحد بجدول أو بمسافة جدولة كان بيلزق
    الاتنين.
    """
    for leftover in list(foot.paragraphs)[1:]:
        foot._element.remove(leftover._p)
    date_line = foot.paragraphs[0]
    date_line.text = ""
    _set_bidi(date_line)
    date_line.alignment = WD_ALIGN_PARAGRAPH.LEFT
    date_line.paragraph_format.space_after = Pt(0)
    if report.stamp:
        stamp = date_line.add_run(f"\u2066{report.stamp}\u2069")
        stamp.font.name = "Consolas"
        stamp.font.size = NOTE_SIZE
        _set_rtl(stamp, arabic=False)
    number_line = foot.add_paragraph()
    # فقرة RTL: من غيرها الكلمتين بيتطبعوا مقلوبين («من ٢ صفحة ٥») لأن الخليط
    # بتاع عربي ورقم بيتظبط باتجاه الفقرة مش باتجاه الران.
    _set_bidi(number_line)
    # وفي فقرة RTL، «left» معناها بداية السطر يعني يمين الصفحة، و«right» هي
    # الناحية الشمال اللي رقم الصفحة بيتكتب فيها.
    number_line.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    number_line.paragraph_format.space_before = Pt(0)
    number_line.paragraph_format.space_after = Pt(0)
    label = number_line.add_run("صفحة " if lang == "ar" else "Page ")
    label.font.name = ARABIC_FONT
    label.font.size = NOTE_SIZE
    _set_rtl(label, arabic=(lang == "ar"))
    _isolated_field(number_line, "PAGE")
    between = number_line.add_run(" من " if lang == "ar" else " of ")
    between.font.name = ARABIC_FONT
    between.font.size = NOTE_SIZE
    _set_rtl(between, arabic=(lang == "ar"))
    _isolated_field(number_line, "NUMPAGES")


def _set_line_spacing(paragraph: Paragraph, size: Pt) -> None:
    """ارتفاع السطر بالنقط، بنفس الرقم اللي التقدير بيحسب بيه.

    من غير السطر ده LibreOffice بيحسب ارتفاع السطر من مقاييس الخط نفسه، وطالع
    أعلى من تقديرنا بنحو ٤٥٪، فتقسيم الصفحات بيتصرف على أرقام مش صحيحة: عنوان
    بيدخل آخر صفحة ومحتواه بينزل اللي بعدها.
    """
    paragraph.paragraph_format.line_spacing = Pt(size.pt * LINE_FACTOR)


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
    _set_line_spacing(paragraph, size)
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
#: اللي الترويسة والتذييل بياخدوه من الطول، زيادة على الهوامش.
HEADER_ALLOWANCE = 24.0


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
    return total * float(size.pt)


#: سطر النص العربي أطول من حجم الخط: ١.٤٢× الحجم بيغطي Noto Naskh.
LINE_FACTOR = 1.42
#: حشوة الصف فوق وتحت النص.
CELL_MARGIN = 5.0

#: هامش أمان في تقدير ارتفاع الجدول وقت القرار إنه يبدأ في الصفحة دي ولا لأ.
#: تقدير ارتفاع الجدول تقريبي، وصف واحد زيادة في الحساب أرخص بكتير من صف بيتقطع
#: في صفحة تانية: الجدول اللي مش داخل بينزل صفحة كاملة بدل ما يتقسم.
TABLE_FIT_SAFETY = 20.0

#: أقصى عدد فقرات بيدخلوا في مجموعة العنوان: عنوان + شرحه.
MAX_LEADING_PARAGRAPHS = 2


def _usable_height(document: DocxDocument) -> float:
    """الطول المتاح على الصفحة الحالية، بالنقط، بعد الهوامش والترويسة."""
    section = document.sections[-1]
    return (
        _points(section.page_height)
        - _points(section.top_margin)
        - _points(section.bottom_margin)
        - HEADER_ALLOWANCE
    )


def _paragraph_height(text: str, size: Pt, usable_width: float) -> float:
    """ارتفاع فقرة: عدد سطورها في العرض المتاح × ارتفاع السطر."""
    width = _text_points(text, size)
    lines = max(1, math.ceil(width / max(usable_width, 1.0)))
    return lines * float(size.pt) * LINE_FACTOR + 6.0


def _table_height(prepared: _Prepared, widths: Sequence[float], size: Pt) -> float:
    """ارتفاع الجدول: أطول خانة في كل صف بتحدد سطور الصف."""
    total = 0.0
    for row in [prepared.headers, *prepared.rows]:
        lines = 1
        for column, text in enumerate(row):
            room = max(widths[column] - CELL_PADDING, 1.0)
            lines = max(lines, math.ceil(_text_points(text, size) / room))
        total += lines * size.pt * LINE_FACTOR + CELL_MARGIN
    return total + 22.0


def _picture_height(path: str, width_inches: float) -> float:
    """ارتفاع الصورة بعد ما تتحجم لعرض الصفحة، من أبعادها الحقيقية."""
    try:
        from PIL import Image  # noqa: PLC0415 - PIL ships with the drawing stack
    except ImportError:  # pragma: no cover - a machine without PIL still exports
        return width_inches * 72.0 * 0.6
    try:
        with Image.open(path) as picture:
            width, height = picture.size
    except OSError:
        return width_inches * 72.0 * 0.6
    return float(width_inches * 72.0 * height / max(width, 1))


class _Pager:
    """كام من الصفحة اتاكل، وإمتى البلوك الجاي ينزل صفحة جديدة."""

    def __init__(self, document: DocxDocument) -> None:
        self.document = document
        self.usable = _usable_height(document)
        self.used = 0.0
        section = document.sections[-1]
        self.usable_width = (
            _points(section.page_width)
            - _points(section.left_margin)
            - _points(section.right_margin)
        )
        self.landscape_width = (
            _points(section.page_height)
            - _points(section.left_margin)
            - _points(section.right_margin)
        )
        self.landscape_height = (
            _points(section.page_width)
            - _points(section.top_margin)
            - _points(section.bottom_margin)
            - HEADER_ALLOWANCE
        )

    def reset(self) -> None:
        """صفحة جديدة ابتدت (تغيير اتجاه، أو فاصل صفحة)."""
        self.used = 0.0

    def fits(self, height: float) -> bool:
        """هل البلوك ده بيدخل في الباقي من الصفحة."""
        return self.used + height <= self.usable

    def advance(self, height: float) -> None:
        """سجّل ارتفاع بلوك اتكتب."""
        self.used += height

    def break_page(self) -> None:
        """انقل اللي جاي لصفحة جديدة."""
        self.document.add_page_break()  # type: ignore[no-untyped-call]  # python-docx ships no stubs
        self.used = 0.0


def _usable_width(document: DocxDocument) -> float:
    """العرض المتاح لجدول في الصفحة الحالية، بالنقط."""
    section = document.sections[-1]
    return (
        _points(section.page_width) - _points(section.left_margin) - _points(section.right_margin)
    )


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


def _numbers_in_column(
    rows: Sequence[Sequence[tuple[str, Decimal, str, str] | str]], column: int
) -> list[Decimal]:
    """الأرقام اللي في عمود واحد، عشان خاناته تتحسب مرة واحدة."""
    numbers: list[Decimal] = []
    for row in rows:
        if column >= len(row):
            continue
        cell = row[column]
        if isinstance(cell, tuple):
            numbers.append(cell[1])
    return numbers


_DrawnCell = tuple[str, Decimal, str, str] | str


def _draw_rows(
    table: Table, one_source: bool
) -> tuple[list[list[_DrawnCell]], list[str], list[list[ProvenanceRef]], list[str]]:
    """تمريرة أولى: الناتج المحسوب لكل خانة، ومصدر كل صف، وملاحظات المعادلات."""
    values: dict[str, Decimal] = {}
    addresses: dict[str, str] = {}
    drawn: list[list[_DrawnCell]] = []
    sources: list[str] = []
    row_refs: list[list[ProvenanceRef]] = []
    notes: list[str] = []
    for row_index, cells in enumerate(table.rows):
        line: list[_DrawnCell] = []
        refs: list[ProvenanceRef] = []
        for column, cell in enumerate(cells):
            if isinstance(cell, NumberCell):
                values[cell.label_ar] = cell.value
                addresses[cell.label_ar] = f"{column_letter(column + 1)}{row_index + 2}"
                line.append(("number", cell.value, cell.unit, cell.note_ar))
            elif isinstance(cell, FormulaCell):
                # المعادلة بتتحسب هنا مرة واحدة، والورق بياخد الناتج.
                line.append(("number", cell.value_from(values), cell.unit, cell.note_ar))
                expression = cell.expression
                for name in cell.dependencies:
                    expression = expression.replace("{" + name + "}", addresses[name])
                notes.append(f"{cell.label_ar} = {expression}")
            else:
                line.append(str(cell))
                continue
            if all(item.source_id != cell.ref.source_id for item in refs):
                refs.append(cell.ref)
        title = "" if one_source else " · ".join(_ref_title(ref) for ref in refs)
        if not one_source:
            # الخانة الأخيرة في الهيدر اسمها «المصدر»، فلازم يكون ليها خانة في
            # كل صف، وإلا العروض بتتحسب على هيدر أطول من الصفوف.
            line.append(title)
        drawn.append(line)
        row_refs.append(refs)
        sources.append(title)
    return drawn, sources, row_refs, notes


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
    drawn, sources, row_refs, notes = _draw_rows(table, one_source)
    # صيغة واحدة لكل عمود: الخانات العشرية بتتحسب من كل قيم العمود مرة واحدة،
    # فمش ممكن 1,250,000 تقعد جنب 1,249,875.50 والشاشة تقول 1,250,000.00.
    places = _places_by_column(table, drawn, len(headers))
    rows: list[list[str]] = []
    numbers: list[list[bool]] = []
    for row in drawn:
        line: list[str] = []
        kinds: list[bool] = []
        for column, cell in enumerate(row):
            if isinstance(cell, tuple):
                line.append(_number_text(cell[1], cell[2], cell[3], places=places[column]))
                kinds.append(True)
            else:
                line.append(cell)
                kinds.append(False)
        rows.append(line)
        numbers.append(kinds)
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
        _set_line_spacing(paragraph, size)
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
            _set_line_spacing(paragraph, size)
            if source_column is not None and column == source_column:
                paragraph.alignment = WD_ALIGN_PARAGRAPH.LEFT
                for order, ref in enumerate(prepared.refs[index]):
                    if order:
                        _hyperlink(paragraph, ref.href(), " · ")
                    _hyperlink(paragraph, ref.href(), _ref_title(ref))
                continue
            if prepared.numbers[index][column]:
                _no_wrap(cell)
                # الرقم جزيرة LTR: من غير LRI/PDI، الفاصلة العشرية بتطلع في سياق
                # عربي كأنها حرف مستقل فبيبقى «100 . 00»، والقوسين في السالب
                # بيتقلبوا. الاتنين بيخلّوا المحاسب يقرا رقم غلط.
                run = paragraph.add_run(f"\u2066{values[column]}\u2069")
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


def _needs_wide_page(prepared: _Prepared, pager: _Pager) -> bool:
    """الجدول مش بيدخل بالطول وبيدخل بالعرض: يعني هياخد صفحة لوحده."""
    if _fit(prepared, pager.usable_width, (BODY_SIZE, MIN_TABLE_SIZE)) is not None:
        return False
    return _fit(prepared, pager.landscape_width, (MIN_TABLE_SIZE,)) is not None


def _joins_the_wide_page(next_section: object, blocks: list[Any], lang: str, pager: _Pager) -> bool:
    """هل القسم ده يتنقل مع القسم اللي بعده على صفحة واحدة بالعرض."""
    following = list(getattr(next_section, "blocks", ()))
    table = next((block for block in following if isinstance(block, Table)), None)
    if table is None or not _needs_wide_page(_prepare(table, lang), pager):
        return False
    here = sum(_block_height(block, lang, pager) for block in blocks)
    heading_height = HEADING_SIZE.pt * LINE_FACTOR + 14.0
    there = heading_height + _block_height(table, lang, pager)
    return bool(here + there <= pager.landscape_height)


def _block_height(block: object, lang: str, pager: _Pager) -> float:
    """ارتفاع بلوك قبل ما يتكتب: فقرة، أو صورة، أو جدول بعروضه المحسوبة."""
    if isinstance(block, Table):
        prepared = _prepare(block, lang)
        fit = _fit(prepared, pager.usable_width, (BODY_SIZE, MIN_TABLE_SIZE))
        if fit is None:
            fit = _fit(prepared, pager.landscape_width, (MIN_TABLE_SIZE,))
        if fit is None:
            return pager.usable + 1.0
        size, widths = fit
        return _table_height(prepared, _scaled(widths, sum(widths)), size)
    if isinstance(block, Figure):
        if block.image_path and Path(block.image_path).exists():
            # نفس عرض العمود اللي الجدول بياخده، وإلا الرسم بيطلع نص عرض النص.
            return _picture_height(block.image_path, pager.usable_width / 72.0) + 20.0
        return 20.0
    paragraph = cast("TextBlock", block)
    text = paragraph.text_ar if lang == "ar" else paragraph.text_en
    return _paragraph_height(text, BODY_SIZE, pager.usable_width)


def _write_table(
    document: DocxDocument, table: Table, lang: str, *, on_wide_page: bool = False
) -> bool:
    """جدول التقرير: العرض من المحتوى، والرقم على سطر واحد، والهيدر بيتكرر.

    بيرجّع True لو الجدول ابتدى صفحة جديدة (صفحة بالعرض)، عشان اللي بعده
    يعرف إن الصفحة فاضية من أولها.
    """
    prepared = _prepare(table, lang)
    caption = table.caption_ar if lang == "ar" else table.caption_en
    usable = _usable_width(document)
    fit = _fit(prepared, usable, (BODY_SIZE, MIN_TABLE_SIZE))
    wide_page_started = on_wide_page
    if fit is None and not on_wide_page:
        _wide_page(document)
        wide_page_started = True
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
        if wide_page_started and not on_wide_page:
            _narrow_page(document)
        return wide_page_started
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
    if wide_page_started and not on_wide_page:
        _narrow_page(document)
    return wide_page_started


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


def _table_of_contents(
    document: DocxDocument, entries: Sequence[tuple[str, int]], lang: str
) -> None:
    """صفحة الفهرس: كل قسم ورقم الصفحة اللي بيبدأ فيها."""
    _paragraph(
        document,
        "الفهرس" if lang == "ar" else "Contents",
        bold=True,
        size=HEADING_SIZE,
        space_before=0.0,
        space_after=8.0,
    )
    grid = document.add_table(rows=0, cols=2)
    grid.autofit = False
    grid._tbl.tblPr.append(OxmlElement("w:bidiVisual"))
    for title, page in entries:
        row = grid.add_row()
        title_cell = row.cells[0]
        title_cell.width = PAGE_WIDTH - PAGE_MARGIN * 2 - Cm(2.5)
        paragraph = title_cell.paragraphs[0]
        _set_bidi(paragraph)
        run = paragraph.add_run(title)
        run.font.name = ARABIC_FONT
        run.font.size = BODY_SIZE
        _set_rtl(run)
        page_cell = row.cells[1]
        page_cell.width = Cm(2.5)
        page_paragraph = page_cell.paragraphs[0]
        page_paragraph.alignment = WD_ALIGN_PARAGRAPH.LEFT
        number = page_paragraph.add_run(f"\u2066{page}\u2069")
        number.font.name = "Consolas"
        number.font.size = BODY_SIZE
        _set_rtl(number, arabic=False)
    document.add_page_break()  # type: ignore[no-untyped-call]  # python-docx ships no stubs


def _title_block(document: DocxDocument, report: Report, lang: str, usable_width: float) -> float:
    """عنوان التقرير أول سطر في المتن، مش في الهيدر بس.

    الهيدر بيحمل العنوان على كل صفحة، لكن أول حاجة القارئ بيشوفها لما يفتح الملف
    كانت «الملخص التنفيذي»: ورقة مش بتتعرف من أول نظرة، والملف اللي بيتبعت لمحمد
    أو للعميل بيفضل بلا عنوان. الـHTML بيكتب `<h1>` بالعنوان، والوورد لازم يطابقه.
    """
    title = report.title_ar if lang == "ar" else report.title_en
    if not title:
        return 0.0
    client = report.client_ar if lang == "ar" else report.client_en
    _paragraph(document, title, bold=True, size=TITLE_SIZE, space_before=0.0, space_after=6.0)
    height = _paragraph_height(title, TITLE_SIZE, usable_width)
    if report.approval_flag:
        # العلامة قبل أي رقم: القارئ لازم يعرف إن الأرقام مش معتمدة قبل ما يبدأ يقرا.
        _paragraph(document, report.approval_flag, bold=True, size=NOTE_SIZE, space_after=6.0)
        height += _paragraph_height(report.approval_flag, NOTE_SIZE, usable_width)
    if client:
        # التقرير لمين: الهيدر كان بيقولها، والصفحة الأولى بقى عنوانها في المتن
        # فلازم تقولها هي كمان.
        _paragraph(document, client, space_after=6.0)
        height += _paragraph_height(client, BODY_SIZE, usable_width)
    return height


def to_docx(  # noqa: PLR0912, PLR0915 - one pass over the blocks of a report
    report: Report,
    path: str | Path,
    *,
    lang: str = "ar",
    toc: Sequence[tuple[str, int]] = (),
) -> Path:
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
        # التذييل سطرين (تاريخ، ورقم صفحة)، فبياخد مساحة جوّه الهامش السفلي.
        section.footer_distance = Cm(1.0)
        section.header_distance = Cm(1.0)
    _header_and_footer(document, report, lang)
    style = document.styles["Normal"]
    style.font.name = ARABIC_FONT
    style.font.size = BODY_SIZE
    fonts = style.element.get_or_add_rPr().get_or_add_rFonts()
    fonts.set(qn("w:cs"), ARABIC_FONT)
    pager = _Pager(document)
    # العنوان أول المتن، والهيدر بيكرره على كل صفحة.
    pager.advance(_title_block(document, report, lang, pager.usable_width))
    if toc:
        _table_of_contents(document, toc, lang)
        pager.reset()
    portrait_width = pager.usable_width
    wide_open = False
    for index, report_section in enumerate(report.sections):
        heading = report_section.heading_ar if lang == "ar" else report_section.heading_en
        heading_height = HEADING_SIZE.pt * LINE_FACTOR + 14.0
        blocks = list(report_section.blocks)
        first_table = next((block for block in blocks if isinstance(block, Table)), None)
        wide_here = first_table is not None and _needs_wide_page(_prepare(first_table, lang), pager)
        # قسم فيه رسمة بس، وبعده قسم محتاج صفحة بالعرض: الاتنين على الصفحة
        # الواسعة، وإلا الرسمة بتقعد لوحدها في صفحة نصها فاضي.
        joins_wide = False
        if (
            not wide_here
            and not wide_open
            and first_table is None
            and index + 1 < len(report.sections)
        ):
            joins_wide = _joins_the_wide_page(report.sections[index + 1], blocks, lang, pager)
        # قسم بيبدأ صفحة جديدة: كشف حساب كل عميل في صفحته.
        if report_section.break_before and index and not wide_open:
            pager.break_page()
        if (wide_here or joins_wide) and not wide_open:
            _wide_page(document)
            pager.reset()
            pager.usable_width = pager.landscape_width
            # وارتفاع الصفحة بيتغيّر مع الاتجاه: صفحة بالعرض ارتفاعها ٨.٢٧ بوصة،
            # مش ١١.٦٩. من غير السطر ده الحساب بيفتكر إن في مكان، والجدول بيتقطع.
            pager.usable = pager.landscape_height
            wide_open = True
        # العنوان وشرحه وأول بلوك في القسم وحدة واحدة: القارئ اللي بيقلب صفحة
        # بيلاقي عنوان بلا جدول، أو صفحة فاضية بين الاتنين.
        group = heading_height
        first = 0
        # `Paragraph` في الملف ده هو فقرة الـdocx؛ فقرة التقرير اسمها `TextBlock`.
        # المقارنة كانت بالاسم الغلط، فالحلقة ما كانتش بتشتغل أبدًا: العنوان
        # والشرح ما كانوش بيتحسبوا مع أول بلوك.
        while first < min(len(blocks), MAX_LEADING_PARAGRAPHS) and isinstance(
            blocks[first], TextBlock
        ):
            group += _block_height(blocks[first], lang, pager)
            first += 1
        if first < len(blocks):
            # نفس هامش الأمان اللي بيتحسب بيه الجدول تحت: من غيره العنوان والشرح
            # بيفضلوا في آخر صفحة والجدول بينزل اللي بعدها، والقارئ بيلاقي عنوان
            # من غير محتواه.
            group += _block_height(blocks[first], lang, pager)
            if isinstance(blocks[first], Table):
                group += TABLE_FIT_SAFETY
        if not pager.fits(group) and pager.used > 0:
            pager.break_page()
        _paragraph(
            document,
            heading,
            bold=True,
            size=HEADING_SIZE,
            space_before=10.0,
            space_after=4.0,
        )
        # العنوان بيفضل مع اللي بعده: من غير كده لو دخل آخر الصفحة، القارئ بيلاقي
        # عنوان زي «٤. حركة الحسابات الشهرية» في صفحة وجدوله في اللي بعدها. حساب
        # الارتفاعات هنا تقدير، والقرار النهائي عند اللي بيقسّم الصفحات، فبنقول
        # له بالخاصية اللي بتخصه.
        document.paragraphs[-1].paragraph_format.keep_with_next = True
        pager.advance(heading_height)
        for block in blocks:
            height = _block_height(block, lang, pager)
            needed = height + (TABLE_FIT_SAFETY if isinstance(block, Table) else 0.0)
            if not isinstance(block, Paragraph) and not pager.fits(needed) and pager.used > 0:
                pager.break_page()
            if isinstance(block, Table):
                if _write_table(document, block, lang, on_wide_page=wide_open):
                    pager.reset()
                else:
                    pager.advance(height)
            elif isinstance(block, Figure):
                if block.image_path and Path(block.image_path).exists():
                    # الرسم بعرض العمود النصي بالكامل، زي الجدول تحته بالظبط.
                    document.add_picture(block.image_path, width=Inches(pager.usable_width / 72.0))
                    _paragraph(
                        document,
                        block.caption_ar if lang == "ar" else block.caption_en,
                    )
                else:
                    _paragraph(document, f"[chart {block.chart_id}] {block.spec_path}")
                pager.advance(height)
            else:
                _paragraph(document, block.text_ar if lang == "ar" else block.text_en)
                # شرح القسم بيفضل مع الجدول اللي بيشرحه، مش في صفحة لوحده.
                document.paragraphs[-1].paragraph_format.keep_with_next = True
                pager.advance(height)
        if wide_open and wide_here:
            _narrow_page(document)
            wide_open = False
            pager.reset()
            pager.usable_width = portrait_width
            pager.usable = _usable_height(document)
    if wide_open:
        _narrow_page(document)
        pager.usable_width = portrait_width
        pager.usable = _usable_height(document)
    _paragraph(document, APPENDIX_HEADING[lang], bold=True, size=HEADING_SIZE)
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
