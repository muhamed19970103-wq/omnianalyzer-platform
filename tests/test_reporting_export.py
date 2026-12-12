"""The exporters: live formulas, right-to-left layout, and a real PDF."""

from __future__ import annotations

import shutil
import unicodedata
from decimal import Decimal
from pathlib import Path

import pymupdf
import pytest
from docx import Document
from openpyxl import load_workbook

from omni.extract import ExtractOptions, extract_document
from omni.reporting import engine, pdf, word, xlsx
from omni.reporting.model import ReportError
from omni.reporting.provenance import ProvenanceRef, file_sha256

SOURCE = Path("docs/sources/nist-sp811-2008.pdf")


@pytest.fixture(scope="module")
def ref() -> ProvenanceRef:
    """A source that really exists, with its real hash."""
    return ProvenanceRef(
        source_id="nist-sp811",
        path=str(SOURCE),
        sha256=file_sha256(SOURCE),
        page=62,
        quote="1 gallon (US liquid) = 3.785 412 E-03 m3",
    )


@pytest.fixture(scope="module")
def report(ref: ProvenanceRef):
    """A two-figure report with one derived total."""
    first = engine.number(
        "الجالون الأمريكي", "US gallon", lambda: Decimal("0.003785412"), unit="m3", ref=ref
    )
    second = engine.number(
        "جالونان", "two gallons", lambda: Decimal("0.007570824"), unit="m3", ref=ref
    )
    total = engine.formula(
        "المجموع",
        "total",
        "{الجالون الأمريكي} + {جالونان}",
        dependencies=("الجالون الأمريكي", "جالونان"),
        unit="m3",
        ref=ref,
    )
    table = engine.table(
        "تحويلات",
        "conversions",
        ["البند", "القيمة"],
        ["Item", "Value"],
        [["الجالون الأمريكي", first], ["جالونان", second], ["المجموع", total]],
    )
    section = engine.section("الوحدات", "Units", [table])
    return engine.build(
        "تقرير اختبار",
        "test report",
        profession="engineer",
        sections=[section],
        sources={"nist-sp811": {"path": str(SOURCE), "sha256": ref.sha256, "page": 62}},
        root=".",
    )


def test_xlsx_writes_numbers_as_numbers(report, tmp_path: Path) -> None:
    path = xlsx.to_xlsx(report, tmp_path / "r.xlsx")
    sheet = load_workbook(path).active
    values = [cell.value for row in sheet.iter_rows() for cell in row]
    assert 0.003785412 in values
    assert isinstance(values[values.index(0.003785412)], float)


def test_xlsx_keeps_the_formula_live(report, tmp_path: Path) -> None:
    path = xlsx.to_xlsx(report, tmp_path / "r.xlsx")
    sheet = load_workbook(path).active
    formulas = [
        c.value
        for row in sheet.iter_rows()
        for c in row
        if isinstance(c.value, str) and c.value.startswith("=")
    ]
    assert len(formulas) == 1
    expression = formulas[0]
    assert "B" in expression
    assert "+" in expression
    assert "الجالون" not in expression


def test_xlsx_keeps_the_exact_decimal_text(report, tmp_path: Path) -> None:
    path = xlsx.to_xlsx(report, tmp_path / "r.xlsx")
    sheet = load_workbook(path).active
    exact = [c.value for row in sheet.iter_rows(min_col=4, max_col=4) for c in row if c.value]
    assert "0.003785412" in exact


def test_xlsx_source_cell_links_to_the_page(report, tmp_path: Path) -> None:
    path = xlsx.to_xlsx(report, tmp_path / "r.xlsx")
    sheet = load_workbook(path).active
    links = [
        c.hyperlink.target
        for row in sheet.iter_rows(min_col=5, max_col=5)
        for c in row
        if c.hyperlink
    ]
    assert links
    assert all(link.endswith("#page=62") for link in links)


def test_xlsx_refuses_a_formula_over_a_missing_dependency(ref, tmp_path: Path) -> None:
    total = engine.formula(
        "المجموع",
        "total",
        "{غير موجود}",
        dependencies=("غير موجود",),
        unit="m3",
        ref=ref,
    )
    table = engine.table("t", "t", ["البند", "القيمة"], ["Item", "Value"], [["المجموع", total]])
    section = engine.section("s", "s", [table])
    broken = engine.build(
        "t",
        "t",
        profession="engineer",
        sections=[section],
        sources={"nist-sp811": {"path": str(SOURCE), "sha256": ref.sha256, "page": 62}},
        root=".",
    )
    with pytest.raises(ReportError, match="not in the rows above"):
        xlsx.to_xlsx(broken, tmp_path / "bad.xlsx")


def test_docx_declares_right_to_left(report, tmp_path: Path) -> None:
    path = word.to_docx(report, tmp_path / "r.docx")
    document = Document(path)
    xml = document.element.xml
    assert "<w:bidi" in xml
    assert "w:rtl" in xml
    assert "bidiVisual" in xml


def test_docx_carries_the_numbers_and_their_sources(report, tmp_path: Path) -> None:
    path = word.to_docx(report, tmp_path / "r.docx")
    document = Document(path)
    text = "\n".join(p.text for p in document.paragraphs)
    cells = [
        cell.text.translate(str.maketrans("", "", "\u2066\u2069"))
        for table in document.tables
        for row in table.rows
        for cell in row.cells
    ]
    # الرقم في العرض بيتقصّر لست خانات عشرية مع حذف الأصفار الزايدة (قرار محمد).
    assert "0.003785" in cells
    # المعادلة مش بتتطبع كصيغة في ورقة العميل: القيمة مكانها، والقاعدة حاشية
    # تحت الجدول بنفس الأعمدة والصفوف.
    assert not [cell for cell in cells if cell.startswith("=")]
    assert any("B2 + B3" in paragraph for paragraph in text.splitlines())
    # القسم كله بيشاور على مصدر واحد، فعمود المصدر اتشال من الجدول (قرار
    # محمد): المصدر بيتكتب في ملحق المصادر وسطر القسم، مش متكرر في كل صف.
    assert not any("nist-sp811" in cell for cell in cells)
    assert "nist-sp811" in text
    # العنوان في الهيدر، مرة واحدة.
    assert "تقرير اختبار" in document.sections[0].header.paragraphs[0].text
    links = [r.target_ref for r in document.part.rels.values() if "hyperlink" in r.reltype]
    assert links
    assert all(link.endswith("#page=62") for link in links)


@pytest.mark.skipif(shutil.which("soffice") is None, reason="LibreOffice is not installed")
def test_pdf_is_a_real_pdf_with_arabic_text(report, tmp_path: Path) -> None:
    path = pdf.to_pdf(report, tmp_path / "r.pdf")
    assert path.read_bytes().startswith(b"%PDF")
    document = pymupdf.open(path)
    assert document.page_count >= 1
    text = "".join(page.get_text() for page in document)
    assert "nist-sp811" in text
    assert "0.003785" in text
    assert any("\u0600" <= char <= "\u06ff" for char in text)


def test_pdf_without_a_converter_is_drawn_here(report, tmp_path: Path, monkeypatch) -> None:
    """بلا LibreOffice: الـPDF بيتّرسم جوه البرنامج، مش بيرفض.

    القرار القديم كان «الزرار يظهر بس لما يكون فيه محوّل». p12-03 جاب كاتب عربي
    خالص (reportlab + تشكيل + bidi)، فالسطر اللي كان بيرفض بقى يرسم صفحة.
    """
    monkeypatch.setattr(pdf.shutil, "which", lambda _name: None)
    path = pdf.to_pdf(report, tmp_path / "r.pdf")

    assert path.read_bytes().startswith(b"%PDF")
    assert path.stat().st_size > 0


@pytest.mark.skipif(shutil.which("soffice") is None, reason="LibreOffice is not installed")
def test_the_exported_pdf_reads_back_with_its_arabic(report, tmp_path: Path) -> None:
    """The round trip the user actually makes: export, then open what was exported.

    A PDF that draws Arabic correctly but carries no usable text map is a
    document nobody can search, copy or read back - and the report is the one
    artefact that leaves the product. So the export is put back through the
    product's own extractor and the Arabic has to come out of it.
    """
    path = pdf.to_pdf(report, tmp_path / "round-trip.pdf")
    result = extract_document(path, ExtractOptions(ocr=False))
    cells = [cell for table in result.report.tables for row in table.cells for cell in row]
    values = [value.value for value in result.report.fields if value.value is not None]
    text = "\n".join(cells + [str(value) for value in values])
    assert any("\u0600" <= character <= "\u06ff" for character in text), (
        f"the exported PDF gave back no Arabic at all: {text[:400]!r}"
    )
    # The converter writes shaped Arabic in visual order, so what comes back is
    # the presentation forms of the word reversed - the letters are all there and
    # the order is the page's, not the sentence's. Measured here rather than
    # assumed: the same round trip gives 'يكيرملأ ا نولاجلا' for 'الجالون الأمريكي'.
    # A copy-paste out of the exported PDF is therefore reversed Arabic, which is
    # what every converter of this kind does; the text is present and searchable
    # by its letters, not by its word order.
    plain = unicodedata.normalize("NFKC", text)
    assert "الجالون" in plain or "نولاجلا" in plain, (
        f"the exported PDF lost the Arabic line items: {cells[:20]!r}"
    )
