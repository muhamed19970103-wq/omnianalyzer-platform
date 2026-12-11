"""P21-38 in the report: the label a reader sees before the first number.

The engine now marks every result that came from an unreviewed rule. A mark that
stays in a dictionary is not visible to the person signing the report, so the
report document carries the words and both page renderers print them above the
first section: HTML directly, and Word, which the PDF export converts.

An approved report prints nothing. A line that says "approved" on every page
stops being read, and the whole point of the label is that it is noticed.
"""

from __future__ import annotations

from pathlib import Path

from docx import Document
from openpyxl import load_workbook

from omni.reporting import html, xlsx
from omni.reporting.engine import build
from omni.reporting.model import Paragraph, Report, Section
from omni.reporting.word import to_docx

FLAG = "غير معتمد — القاعدة لم تُراجع"
PACK = "eg-vat"


def report_with(flag: str = "") -> Report:
    """A one-section report, with or without the label."""
    section = Section(
        heading_ar="الأرقام",
        heading_en="Figures",
        blocks=(Paragraph(text_ar="نص التقرير", text_en="report text"),),
    )
    return Report(
        title_ar="تقرير ضريبي",
        title_en="Tax report",
        profession="accountant",
        sections=(section,),
        approval_flag=flag,
    )


class TestTheHtmlPage:
    """The page a reader opens in a browser."""

    def test_an_approved_report_prints_no_banner(self) -> None:
        """Nothing to say, nothing printed."""
        page = html.to_html(report_with())
        assert FLAG not in page
        assert 'role="note"' not in page

    def test_the_label_is_printed_above_the_first_section(self) -> None:
        """The reader sees the state of the numbers before reading the numbers."""
        page = html.to_html(report_with(FLAG))
        assert FLAG in page
        assert page.index(FLAG) < page.index("الأرقام")
        assert 'role="note"' in page

    def test_the_label_is_escaped_like_any_other_text(self) -> None:
        """The words come from a pack, so they are text, not markup."""
        page = html.to_html(report_with("<script>x</script>"))
        assert "<script>" not in page
        assert "&lt;script&gt;" in page


class TestTheDocument:
    """The Word file, and the PDF made from it."""

    def test_the_label_is_a_paragraph_of_the_document(self, tmp_path: Path) -> None:
        """A reader of the Word file sees the same words as the reader of the page."""
        path = to_docx(report_with(FLAG), tmp_path / "report.docx")
        text = "\n".join(paragraph.text for paragraph in Document(str(path)).paragraphs)
        assert FLAG in text

    def test_an_approved_document_does_not_carry_it(self, tmp_path: Path) -> None:
        """The approved file says nothing about approval."""
        path = to_docx(report_with(), tmp_path / "report.docx")
        text = "\n".join(paragraph.text for paragraph in Document(str(path)).paragraphs)
        assert FLAG not in text


class TestTheWorkbook:
    """The workbook a reader opens in Excel, where the numbers are worked on."""

    def test_the_label_is_on_the_cover_sheet(self, tmp_path: Path) -> None:
        """The first sheet says it before the first table, like the page does."""
        path = xlsx.to_xlsx(report_with(FLAG), tmp_path / "report.xlsx")
        cover = load_workbook(str(path)).active
        assert cover.cell(row=2, column=1).value == FLAG

    def test_an_approved_workbook_says_nothing(self, tmp_path: Path) -> None:
        """No label, and the row it would have taken stays empty."""
        path = xlsx.to_xlsx(report_with(), tmp_path / "report.xlsx")
        cover = load_workbook(str(path)).active
        assert cover.cell(row=2, column=1).value is None


class TestTheStoredForm:
    """The report's own JSON, which a rebuilt report is read back from."""

    def test_the_label_survives_the_round_trip(self) -> None:
        """A stored report still says, later, that its numbers were not approved."""
        assert report_with(FLAG).to_dict()["approval_flag"] == FLAG

    def test_an_approved_report_stores_no_label(self) -> None:
        """A report that carries nothing keeps exactly the shape it had before the field."""
        assert "approval_flag" not in report_with().to_dict()


def built_report(packs: tuple[str, ...] = (PACK,)) -> Report:
    """A report assembled through the engine, with the packs the engine was told about."""
    section = Section(
        heading_ar="الأرقام",
        heading_en="Figures",
        blocks=(Paragraph(text_ar="نص التقرير", text_en="report text"),),
    )
    return build(
        "تقرير ضريبي",
        "Tax report",
        profession="accountant",
        sections=(section,),
        sources={},
        unreviewed_packs=packs,
    )


class TestTheEngineNamesThePacks:
    """The printed file names the rules behind the numbers, not just their state.

    "not approved" alone is a general warning. A client or an auditor reading the
    paper has to see which packs produced the figures, and the sentence has to
    appear once: twice is how a reader learns to skip it.
    """

    def test_the_report_names_the_pack_in_one_sentence(self) -> None:
        """The engine builds the words, and they carry the pack's name."""
        report = built_report()
        assert report.approval_flag.startswith(FLAG)
        assert PACK in report.approval_flag
        assert report.approval_flag.count(FLAG) == 1

    def test_the_page_names_the_pack_once(self) -> None:
        """HTML: the name is on the page, and the warning is printed once."""
        page = html.to_html(built_report())
        assert PACK in page
        assert page.count(FLAG) == 1

    def test_the_word_file_names_the_pack_once(self, tmp_path: Path) -> None:
        """Word, and the PDF converted from it, carry the name in one paragraph."""
        path = to_docx(built_report(), tmp_path / "report.docx")
        text = "\n".join(paragraph.text for paragraph in Document(str(path)).paragraphs)
        assert PACK in text
        assert text.count(FLAG) == 1

    def test_the_workbook_names_the_pack_once(self, tmp_path: Path) -> None:
        """XLSX: the cover cell names the pack, and nothing repeats the sentence."""
        path = xlsx.to_xlsx(built_report(), tmp_path / "report.xlsx")
        cover = load_workbook(str(path)).active
        cells = [
            cell.value
            for row in cover.iter_rows()
            for cell in row
            if isinstance(cell.value, str) and FLAG in cell.value
        ]
        assert len(cells) == 1
        assert PACK in cells[0]

    def test_a_report_with_no_unreviewed_pack_says_nothing(self) -> None:
        """Every pack signed: no sentence, and no pack name to look for."""
        report = built_report(packs=())
        assert report.approval_flag == ""
        assert FLAG not in html.to_html(report)
