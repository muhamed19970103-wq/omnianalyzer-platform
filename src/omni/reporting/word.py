"""Word export with Arabic right-to-left layout.

Word shapes Arabic itself, so the text goes in unshaped and the document
declares the direction instead: every paragraph carries ``w:bidi``, every run
carries ``w:rtl``, and tables carry ``w:bidiVisual`` so the first column reads
as the rightmost one. Numbers stay left-to-right inside their cell.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Final

from docx import Document
from docx.document import Document as DocxDocument
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt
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

__all__ = ["to_docx"]

ARABIC_FONT = "Noto Naskh Arabic"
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
    body = OxmlElement("w:t")
    body.text = placeholder
    run.append(body)
    field_element.append(run)
    paragraph._p.append(field_element)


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
    # The footer is laid out left to right: a date and a page number are Latin
    # digits, and in a right-to-left paragraph a bidi pass moves their hyphens
    # away from them ("2026 12 10" with two stray lines). The Arabic words in it
    # are runs of their own, so they still shape and read right to left.
    foot.alignment = WD_ALIGN_PARAGRAPH.LEFT
    if report.stamp:
        stamp = foot.add_run(f"{report.stamp} · ")
        stamp.font.name = "Consolas"
        stamp.font.size = NOTE_SIZE
        _set_rtl(stamp, arabic=False)
    label = foot.add_run("صفحة " if lang == "ar" else "Page ")
    label.font.name = ARABIC_FONT
    label.font.size = NOTE_SIZE
    _set_rtl(label, arabic=(lang == "ar"))
    _field(foot, "PAGE")
    between = foot.add_run(" من " if lang == "ar" else " of ")
    between.font.name = ARABIC_FONT
    between.font.size = NOTE_SIZE
    _set_rtl(between, arabic=(lang == "ar"))
    _field(foot, "NUMPAGES")


def _paragraph(
    document: DocxDocument, text: str, *, bold: bool = False, size: Pt = BODY_SIZE
) -> Paragraph:
    """A right-to-left paragraph in the body font."""
    paragraph = document.add_paragraph()
    _set_bidi(paragraph)
    # مفيش `jc="right"` هنا بقصد: الفقرة معلّمة bidi، فبدايتها على اليمين لوحدها.
    # و«right» مع bidi بتطلع في LibreOffice على الشمال، فالسطر بيبان مقلوب.
    run = paragraph.add_run(text)
    run.bold = bold
    run.font.size = size
    run.font.name = ARABIC_FONT
    _set_rtl(run)
    return paragraph


def _write_table(  # noqa: PLR0912, PLR0915 - one pass over the cells of one table
    document: DocxDocument, table: Table, lang: str
) -> None:
    """Write one table with its source column as links."""
    _paragraph(document, table.caption_ar if lang == "ar" else table.caption_en, bold=True)
    headers = table.headers_ar if lang == "ar" else table.headers_en
    width = max([len(headers)] + [len(row) for row in table.rows])
    grid = document.add_table(rows=1, cols=width + 1)
    grid.style = "Table Grid"
    bidi = OxmlElement("w:bidiVisual")
    grid._tbl.tblPr.append(bidi)
    # عمود المصدر بيتشال لما كل صفوف القسم بتشاور على نفس الملف: عمود بيكرر
    # نفس الاسم في كل صف مش بيضيف حاجة، وسطر القسم فوق بيقول الملف والبصمة.
    refs_all = {
        cell.ref.source_id
        for row in table.rows
        for cell in row
        if isinstance(cell, (NumberCell, FormulaCell))
    }
    one_source = len(refs_all) <= 1
    header_cells = grid.rows[0].cells
    if one_source:
        header_cells[-1].text = ""
    column_names = [*headers] if one_source else [*headers, "المصدر" if lang == "ar" else "Source"]
    for index, name in enumerate(column_names):
        header_cells[index].text = ""
        run = header_cells[index].paragraphs[0].add_run(name)
        run.bold = True
        run.font.size = BODY_SIZE
        run.font.name = ARABIC_FONT
        _set_rtl(run)
        _set_bidi(header_cells[index].paragraphs[0])
    addresses: dict[str, str] = {}
    for offset, cells in enumerate(table.rows, start=2):
        row = grid.add_row().cells
        refs: list[object] = []
        for index, cell in enumerate(cells):
            target = row[index].paragraphs[0]
            if isinstance(cell, (NumberCell, FormulaCell)):
                if isinstance(cell, NumberCell):
                    # The real cell this figure landed in: its column letter and its
                    # row. It used to be `B{row}` for every figure, so a formula over
                    # a column-A figure pointed the reader at column B.
                    addresses[cell.label_ar] = f"{column_letter(index + 1)}{offset}"
                    run = target.add_run(_number_text(cell.value, cell.unit, cell.note_ar))
                    run.font.name = "Consolas"
                else:
                    expression = cell.expression
                    for name in cell.dependencies:
                        if name not in addresses:
                            raise ReportError(
                                f"{cell.label_ar}: dependency {name!r} is not in the rows above it"
                            )
                        expression = expression.replace("{" + name + "}", addresses[name])
                    run = target.add_run("=" + expression)
                    run.italic = True
                    run.font.name = "Consolas"
                run.font.size = BODY_SIZE
                _set_rtl(run, arabic=False)
                # تقرير عربي: الرقم يقف على يمين خانته زي النص العربي جنبه.
                target.alignment = WD_ALIGN_PARAGRAPH.RIGHT
                if all(item.source_id != cell.ref.source_id for item in refs):
                    refs.append(cell.ref)
            else:
                _set_bidi(target)
                run = target.add_run(str(cell))
                run.font.size = BODY_SIZE
                run.font.name = ARABIC_FONT
                _set_rtl(run)
        # خانة المصدر بتتكتب مرة واحدة للصف: صف فيه تلات أرقام من نفس الملف
        # كان بيطبع اسم المصدر تلات مرات ورا بعض.
        if one_source:
            row[-1].text = ""
            continue
        link = row[-1].paragraphs[0]
        link.alignment = WD_ALIGN_PARAGRAPH.LEFT
        for position, item in enumerate(refs):
            if position:
                _hyperlink(link, item.href(), " · ")
            _hyperlink(link, item.href(), _ref_words(item))
    if one_source:
        # العنوان الفاضي بيسيب خط عمود في الترويسة، فبنشيل الخانة نفسها من كل
        # صف ومن شبكة الجدول، مش بنمسح نصها وبس.
        for row in grid.rows:
            cells = row.cells
            if len(cells) > 1:
                row._tr.remove(cells[-1]._tc)
        grid_columns = grid._tbl.tblGrid.findall(qn("w:gridCol"))
        if grid_columns:
            grid._tbl.tblGrid.remove(grid_columns[-1])


def to_docx(report: Report, path: str | Path, *, lang: str = "ar") -> Path:
    """Write the report to a Word document."""
    if lang not in ("ar", "en"):
        raise ReportError(f"lang must be 'ar' or 'en', not {lang!r}")
    document = Document()
    _header_and_footer(document, report, lang)
    style = document.styles["Normal"]
    style.font.name = ARABIC_FONT
    style.font.size = BODY_SIZE
    fonts = style.element.get_or_add_rPr().get_or_add_rFonts()
    fonts.set(qn("w:cs"), ARABIC_FONT)
    _paragraph(
        document,
        report.title_ar if lang == "ar" else report.title_en,
        bold=True,
        size=TITLE_SIZE,
    )
    for section in report.sections:
        _paragraph(
            document,
            section.heading_ar if lang == "ar" else section.heading_en,
            bold=True,
            size=HEADING_SIZE,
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
        _hyperlink(line, source.href(), _ref_words(source))
        run = line.add_run(f" | {source.path} | sha256 {source.sha256}")
        run.font.name = "Consolas"
        run.font.size = NOTE_SIZE
        _set_rtl(run, arabic=False)
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    document.save(str(target))
    return target
