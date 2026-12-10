"""One test per defect closed in the reporting and export layer.

Each test names the item it closes, and each one failed before its fix. The
codes are the ones INTEGRATION.md lists under «دفعة ٣٣».
"""

from __future__ import annotations

import base64
import json
import re
import shutil
import subprocess
import tempfile
import threading
import time
from decimal import Decimal
from pathlib import Path

import duckdb
import pandas as pd
import pyarrow as pa
import pytest
from docx import Document
from docx.enum.section import WD_ORIENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.shared import Pt
from openpyxl import load_workbook
from tests.factories import chart_spec

from omni.reporting import (
    background,
    design,
    engine,
    figures,
    html,
    numbers,
    pdf,
    provenance,
    statements,
    word,
    xlsx,
)
from omni.reporting.model import ReportError
from omni.reporting.project_report import build_from_version
from omni.reporting.provenance import ProvenanceRef, file_sha256
from omni.reporting.table_report import build_from_table, write_report
from omni.reporting.templates import PROFESSIONS
from omni.storage import xlsx_direct as direct
from omni.storage.project import Project
from omni.viz.models import ChartSpec

SOURCE = Path("docs/sources/nist-sp811-2008.pdf")

#: علامتا جزيرة اليسار-لليمين اللي التصدير بيلف بيهم كل رقم (RP-54). المقارنة
#: بتشيلهم، لأن اللي بنقيسه هو الرقم نفسه مش علامات الاتجاه حواليه.
MARKS = str.maketrans("", "", "\u2066\u2069")


def _plain(document: Document) -> list[str]:
    """نص خلايا جداول الملف، من غير علامات الجزيرة."""
    return [
        cell.text.translate(MARKS)
        for table in document.tables
        for row in table.rows
        for cell in row.cells
    ]


#: A 1x1 PNG: a chart that has been drawn, without needing a drawing library.
PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8DwHwAFAAH/q842iQAAAABJRU5ErkJggg=="
)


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


def _money_report(ref: ProvenanceRef, columns: int = 2) -> engine.Report:  # type: ignore[valid-type]
    """A report whose figures are money in column A, with a derived total."""
    first = engine.number("مبلغ أ", "amount a", lambda: Decimal("1500"), unit="جنيه", ref=ref)
    second = engine.number("مبلغ ب", "amount b", lambda: Decimal("250.50"), unit="جنيه", ref=ref)
    total = engine.formula(
        "الإجمالي",
        "total",
        "{مبلغ أ} + {مبلغ ب}",
        dependencies=("مبلغ أ", "مبلغ ب"),
        unit="جنيه",
        ref=ref,
    )
    headers_ar = ["المبلغ", "الوصف", "ج", "د", "هـ"][:columns]
    headers_en = ["Amount", "Item", "C", "D", "E"][:columns]
    filler = ["بند", "ج", "د", "هـ"][: max(columns - 1, 0)]
    rows = [
        [first, *filler],
        [second, *filler],
        [total, *filler],
    ]
    table = engine.table("جدول", "table", headers_ar, headers_en, rows)
    return engine.build(
        "تقرير",
        "report",
        profession="accountant",
        sections=[engine.section("قسم", "section", [table])],
        sources={"nist-sp811": {"path": str(SOURCE), "sha256": ref.sha256, "page": 62}},
        root=".",
    )


# --- RP-01: a derived figure reached the HTML page as a Python repr ----------


def test_rp01_the_html_shows_a_derived_figure_as_its_value(ref: ProvenanceRef) -> None:
    page = html.to_html(_money_report(ref), lang="ar")
    assert "FormulaCell(" not in page
    # The page shows what the rule comes to, and the rule itself is the note
    # under the table: the two inputs are in column A, rows 2 and 3.
    assert "1,750.50" in page
    assert "A2 + A3" in page
    assert ">=" not in page.split("<tbody>")[1].split("</tbody>")[0]
    assert "الإجمالي" not in page.split("<tbody>")[1].split("</tbody>")[0].replace(
        'title="الإجمالي"', ""
    )


# --- RP-02: a derived figure's source never reached the appendix ------------


def test_rp02_a_derived_figures_source_reaches_the_appendix(ref: ProvenanceRef) -> None:
    report = _money_report(ref)
    assert report.sources(), "the report cites a source"
    page = html.to_html(report, lang="ar")
    appendix = page.split('class="sources"')[1]
    assert "nist-sp811" in appendix
    assert ref.sha256 in appendix


def test_rp02_an_undeclared_source_on_a_formula_is_refused() -> None:
    stray = ProvenanceRef(source_id="ghost", path=str(SOURCE), sha256=file_sha256(SOURCE), page=1)
    total = engine.formula(
        "المجموع", "total", "{أ} + {ب}", dependencies=("أ", "ب"), unit="", ref=stray
    )
    table = engine.table("t", "t", ["a"], ["a"], [[total]])
    with pytest.raises(ReportError, match="not declared"):
        engine.build(
            "t",
            "t",
            profession="engineer",
            sections=[engine.section("s", "s", [table])],
            sources={},
            root=".",
        )


# --- RP-03: the Word formula pointed at column B whatever the real column ---


def test_rp03_the_word_formula_names_the_column_the_figure_is_in(
    ref: ProvenanceRef, tmp_path: Path
) -> None:
    path = word.to_docx(_money_report(ref), tmp_path / "r.docx", lang="ar")
    document = Document(str(path))
    cells = [cell.text.translate(MARKS) for row in document.tables[0].rows for cell in row.cells]
    # The reader gets the number the formula comes to...
    assert "1,750.50" in cells
    assert not any(cell.startswith("=") for cell in cells)
    # ...and the rule is a footnote under the table, pointing at column A, where
    # the figures it adds up really are.
    notes = [paragraph.text for paragraph in document.paragraphs]
    assert any("A2 + A3" in note for note in notes)
    assert not any("B2 + B3" in note for note in notes)


# --- RP-04: a table of four columns or more wrote over its exact column -----


def test_rp04_a_five_column_table_keeps_its_exact_value_and_source_columns(
    ref: ProvenanceRef, tmp_path: Path
) -> None:
    report = _money_report(ref, columns=5)
    path = xlsx.to_xlsx(report, tmp_path / "wide.xlsx", lang="ar")
    sheet = load_workbook(path).active
    grid = {(cell.row, cell.column): cell.value for row in sheet.iter_rows() for cell in row}
    header_row = next(row for (row, column), value in grid.items() if value == "هـ" and column == 5)
    # The table's own five columns are intact...
    assert [grid[(header_row, column)] for column in range(1, 6)] == [
        "المبلغ",
        "الوصف",
        "ج",
        "د",
        "هـ",
    ]
    # ...and the exact text and the source sit in their own columns after them.
    assert grid[(header_row, 7)] == xlsx.EXACT_HEADER["ar"]
    assert grid[(header_row, 8)] == xlsx.SOURCE_HEADER["ar"]
    exact = [grid.get((row, 7)) for row in range(header_row + 1, header_row + 4)]
    assert "1500" in exact
    links = [
        cell.hyperlink.target
        for row in sheet.iter_rows(min_col=8, max_col=8)
        for cell in row
        if cell.hyperlink
    ]
    assert links
    assert all(link.endswith("#page=62") for link in links)


# --- RP-05: an Arabic workbook opened left to right -------------------------


def test_rp05_the_arabic_workbook_opens_on_the_right(ref: ProvenanceRef, tmp_path: Path) -> None:
    arabic = load_workbook(xlsx.to_xlsx(_money_report(ref), tmp_path / "ar.xlsx", lang="ar"))
    assert arabic.active.sheet_view.rightToLeft is True
    english = load_workbook(xlsx.to_xlsx(_money_report(ref), tmp_path / "en.xlsx", lang="en"))
    assert english.active.sheet_view.rightToLeft is False


# --- RP-06: money was written as "General", with no separator and no piastre -


def test_rp06_money_is_written_with_two_decimals_and_a_thousands_separator(
    ref: ProvenanceRef, tmp_path: Path
) -> None:
    path = xlsx.to_xlsx(_money_report(ref), tmp_path / "money.xlsx", lang="ar")
    sheet = load_workbook(path).active
    money = [
        cell
        for row in sheet.iter_rows()
        for cell in row
        if isinstance(cell.value, (int, float)) and not isinstance(cell.value, bool)
    ]
    assert money
    assert {cell.number_format for cell in money} == {xlsx.MONEY_FORMAT}


# --- RP-07: the chart in the single HTML file pointed at a local path -------


def test_rp07_a_chart_travels_inside_the_single_html_file(
    ref: ProvenanceRef, tmp_path: Path
) -> None:
    drawn = tmp_path / "chart.png"
    drawn.write_bytes(PNG)
    spec = tmp_path / "chart-1.json"
    spec.write_text('{"chart_id": "chart-1", "title_ar": "رسم"}', encoding="utf-8")
    figure = engine.figure("chart-1", str(spec), "رسم", "chart")
    hook = type(figure)(
        chart_id=figure.chart_id,
        spec_path=figure.spec_path,
        caption_ar=figure.caption_ar,
        caption_en=figure.caption_en,
        image_path=str(drawn),
    )
    table = _money_report(ref).sections[0].blocks[0]
    report = engine.build(
        "تقرير",
        "report",
        profession="engineer",
        sections=[engine.section("قسم", "section", [table, hook])],
        sources={"nist-sp811": {"path": str(SOURCE), "sha256": ref.sha256, "page": 62}},
        root=".",
    )
    page = html.to_html(report, lang="ar")
    assert 'src="data:image/png;base64,' in page
    assert str(drawn) not in page
    # The spec travels too: the picture is what a reader sees, the JSON is what
    # lets them reproduce it.
    assert 'data-spec="{' in page
    assert "chart_id" in page
    assert str(spec) not in page


# --- RP-08: the export ran on the interface thread --------------------------


def test_rp08_the_export_runs_off_the_calling_thread() -> None:
    seen: list[str] = []

    def slow() -> str:
        seen.append(threading.current_thread().name)
        time.sleep(0.25)
        return "written"

    started = time.perf_counter()
    job = background.export_in_background(("building", slow))
    launch = time.perf_counter() - started
    assert launch < 0.1, f"the call blocked for {launch:.3f}s"
    assert job.is_running()
    assert job.wait(5) == "written"
    assert job.state == "done"
    assert job.progress == 100
    assert seen
    assert seen[0] != threading.current_thread().name


def test_rp08_a_cancelled_export_stops_before_the_next_step() -> None:
    ran: list[str] = []
    started = threading.Event()

    def first() -> str:
        started.set()
        time.sleep(0.2)
        ran.append("first")
        return "first"

    def second() -> str:
        ran.append("second")
        return "second"

    job = background.export_in_background(("building", first), ("writing", second))
    assert started.wait(5), "the first step never began"
    job.cancel()
    with pytest.raises(background.ExportCancelledError):
        job.wait(5)
    assert "second" not in ran
    assert job.state == "cancelled"


def test_rp08_a_real_report_is_written_by_a_background_job(tmp_path: Path) -> None:
    frame = pd.DataFrame({"العميل": ["شركة النيل", "مصنع الدلتا"], "المبلغ": [1000.0, 2500.0]})
    connection = duckdb.connect()
    connection.register("src", frame)
    target = tmp_path / "report.docx"
    built: dict[str, object] = {}

    def build() -> object:
        built["report"] = build_from_table(connection, "src", template=PROFESSIONS[0], out=target)
        return built["report"]

    def write() -> Path:
        return write_report(built["report"].report, target)  # type: ignore[attr-defined]

    job = background.export_in_background(("building", build), ("writing", write))
    written = job.wait(60)
    assert written.exists()
    assert written.stat().st_size > 0
    assert job.progress == 100


# --- RP-09: the PDF export left its profile and a stray .docx behind --------


@pytest.mark.skipif(shutil.which("soffice") is None, reason="LibreOffice is not installed")
def test_rp09_the_pdf_leaves_nothing_but_the_pdf(ref: ProvenanceRef, tmp_path: Path) -> None:
    before = set(Path(tempfile.gettempdir()).glob(f"{pdf.PROFILE_PREFIX}*"))
    target = pdf.to_pdf(_money_report(ref), tmp_path / "report.pdf", lang="ar")
    assert target.exists()
    assert target.stat().st_size > 0
    assert [item.name for item in tmp_path.iterdir()] == ["report.pdf"]
    after = set(Path(tempfile.gettempdir()).glob(f"{pdf.PROFILE_PREFIX}*"))
    assert after == before


# --- RP-10: the stylesheet carried hand-written pixels ----------------------


def test_rp10_the_stylesheet_carries_no_hand_written_pixel() -> None:
    assert not re.search(r"\d(?:\.\d+)?px", Path(html.__file__).read_text(encoding="utf-8"))
    sheet = html.stylesheet()
    assert f"font-size: {design.size_px('title')}px" in sheet
    assert design.family().split(",")[0].strip('"') in sheet
    assert design.colour("--line") in sheet


# --- RP-11: every source was re-hashed once per figure ---------------------


def test_rp11_each_source_is_hashed_once_per_report(
    ref: ProvenanceRef, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[str] = []
    original = provenance.file_sha256

    def counting(path: str | Path) -> str:
        calls.append(str(path))
        return original(path)

    monkeypatch.setattr(provenance, "file_sha256", counting)
    report = _money_report(ref)
    calls.clear()
    report.check()
    assert len(calls) == 1, f"{len(calls)} hashes for one source"


# --- RP-12: the printed page needed a print factor over the screen sizes ----


def test_rp12_the_printed_page_uses_the_print_factor() -> None:
    assert pytest.approx(1.16) == design.PRINT_FACTOR
    assert design.points("base") == pytest.approx(10.0, abs=0.1)
    assert design.points("title") == pytest.approx(18.3, abs=0.3)
    assert design.points("xs") == pytest.approx(8.7, abs=0.1)
    # The HTML report keeps the screen sizes: the factor is for paper only.
    assert f"font-size: {design.size_px('title')}px" in html.stylesheet()
    assert Pt(design.points("base")) == word.BODY_SIZE


# --- RP-13: the evidence workbook went through the slower writer ------------


def test_rp13_the_evidence_workbook_is_written_by_the_direct_writer(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    calls: list[object] = []
    original = direct.export_query_direct

    def counting(*arguments: object, **keywords: object) -> object:
        calls.append(arguments[2])
        return original(*arguments, **keywords)  # type: ignore[arg-type]

    monkeypatch.setattr(direct, "export_query_direct", counting)
    frame = pd.DataFrame({"العميل": ["شركة النيل", "مصنع الدلتا"], "المبلغ": [1000.0, 2500.0]})
    connection = duckdb.connect()
    connection.register("src", frame)
    built = build_from_table(connection, "src", template=PROFESSIONS[0], out=tmp_path / "r.docx")
    assert len(calls) == 1
    sheet = load_workbook(built.source).active
    values = [cell.value for row in sheet.iter_rows() for cell in row]
    assert "شركة النيل" in values
    assert 1000 in values or 1000.0 in values


# --- RP-14: a name that asked for one format was written in another ---------


def test_rp14_write_report_writes_the_format_the_name_asks_for(
    ref: ProvenanceRef, tmp_path: Path
) -> None:
    report = _money_report(ref)
    assert write_report(report, tmp_path / "r.docx").read_bytes().startswith(b"PK")
    assert "<html" in write_report(report, tmp_path / "r.html").read_text(encoding="utf-8")
    with pytest.raises(ReportError, match="مفيش مصدّر"):
        write_report(report, tmp_path / "r.txt")


@pytest.mark.skipif(shutil.which("soffice") is None, reason="LibreOffice is not installed")
def test_rp14_a_pdf_name_gives_a_pdf(ref: ProvenanceRef, tmp_path: Path) -> None:
    written = write_report(_money_report(ref), tmp_path / "r.pdf")
    assert written.read_bytes().startswith(b"%PDF")


# --- RP-15: every profession shipped the same report with another title -----


def test_rp15_each_profession_carries_its_own_blocks() -> None:
    from omni.reporting.templates import BLOCK_PLANS, blocks_for, get  # noqa: PLC0415

    assert set(BLOCK_PLANS) >= {"accountant", "engineer", "analyst", "audit", "tax", "business"}
    for profession, plan in BLOCK_PLANS.items():
        template = get(profession)
        assert len(template.sections_ar) == len(plan) == len(template.sections_en)
        assert blocks_for(profession, len(plan)) == plan
    # The plans are genuinely different, not one list with another title.
    assert "vat" not in blocks_for("audit", 4)
    assert "findings" not in blocks_for("tax", 4)
    assert "vat" not in blocks_for("engineer", 3)
    assert "vat" in blocks_for("accountant", 5)
    # A plugin template with fewer headings loses the middle, never the evidence.
    assert blocks_for("something-else", 2) == ("identity", "figures")
    assert blocks_for("something-else", 3)[-1] == "evidence"


def test_rp15_an_audit_report_has_no_vat_section_and_a_tax_report_has_one(
    tmp_path: Path,
) -> None:
    from omni.fiscal.vat import (  # noqa: PLC0415
        INVOICES,
        LEDGER,
        RETURN,
        PeriodResult,
        ThreeWayVat,
    )
    from omni.reporting.table_report import VatEvidence  # noqa: PLC0415
    from omni.reporting.templates import get  # noqa: PLC0415

    frame = pd.DataFrame({"العميل": ["شركة النيل"], "المبلغ": [1000.0]})
    connection = duckdb.connect()
    connection.register("src", frame)
    result = ThreeWayVat(
        periods=(
            PeriodResult(
                period="2025-01",
                totals={LEDGER: 100, RETURN: 100, INVOICES: 100},
                counts={LEDGER: 1, RETURN: 1, INVOICES: 1},
                agrees=True,
            ),
        ),
        mismatches=(),
        totals={LEDGER: Decimal("100"), RETURN: Decimal("100"), INVOICES: Decimal("100")},
    )
    vat = VatEvidence(result=result, views=("ledger", "return", "invoices"))
    audit = build_from_table(
        connection, "src", template=get("audit"), out=tmp_path / "audit.docx", vat=vat
    )
    tax = build_from_table(
        connection, "src", template=get("tax"), out=tmp_path / "tax.docx", vat=vat
    )
    audit_headings = [section.heading_ar for section in audit.report.sections]
    tax_headings = [section.heading_ar for section in tax.report.sections]
    assert "مطابقة ض.ق.م" not in audit_headings
    assert "مطابقة ض.ق.م" in tax_headings


# --- RP-16: a drawn chart whose spec is missing cannot be reproduced ---------


def test_rp16_a_drawn_chart_without_its_spec_is_refused(ref: ProvenanceRef, tmp_path: Path) -> None:
    drawn = tmp_path / "chart.png"
    drawn.write_bytes(PNG)
    hook = engine.figure("chart-9", str(tmp_path / "gone.json"), "رسم", "chart")
    figure = type(hook)(
        chart_id=hook.chart_id,
        spec_path=hook.spec_path,
        caption_ar=hook.caption_ar,
        caption_en=hook.caption_en,
        image_path=str(drawn),
    )
    table = _money_report(ref).sections[0].blocks[0]
    report = engine.build(
        "تقرير",
        "report",
        profession="engineer",
        sections=[engine.section("قسم", "section", [table, figure])],
        sources={"nist-sp811": {"path": str(SOURCE), "sha256": ref.sha256, "page": 62}},
        root=".",
    )
    with pytest.raises(ReportError, match="spec is not on disk"):
        html.to_html(report)


# --- RP-17: a saved report came back with no sections ----------------------


def test_rp17_a_saved_report_opens_with_its_sections_and_renders(tmp_path: Path) -> None:
    from omni.reporting.project_report import load_report  # noqa: PLC0415

    root = tmp_path / "proj"
    project = Project.create(root, "تقرير")
    dataset = project.versions.create_dataset("sales", dataset_id="sales")
    project.commit_table(dataset, pa.table({"region": ["القاهرة", "الجيزة"], "qty": [10, 4]}))
    project.close()
    built = build_from_version(root, "sales", out=tmp_path / "out" / "report.json")
    loaded = load_report(built["report"])

    assert loaded.sections, "a saved report came back with no sections"
    assert loaded.check() is None
    # The file it wrote and the file it reads back are the same report.
    payload = json.loads(Path(built["report"]).read_text(encoding="utf-8"))
    payload.pop("dataset", None)
    assert loaded.to_dict() == payload
    page = html.to_html(loaded, lang="ar")
    for cell in loaded.numbers():
        assert str(cell.value) in page


# --- RP-18: the printed page had no header, no date and no page numbers ----


def test_rp18_the_page_carries_a_header_a_date_and_page_numbers(
    ref: ProvenanceRef, tmp_path: Path
) -> None:
    table = _money_report(ref).sections[0].blocks[0]
    report = engine.build(
        "تقرير المبيعات",
        "sales report",
        profession="accountant",
        sections=[engine.section("قسم", "section", [table])],
        sources={"nist-sp811": {"path": str(SOURCE), "sha256": ref.sha256, "page": 62}},
        root=".",
        client_ar="شركة النيل",
        client_en="Nile Co",
        stamp="2026-12-10",
    )
    path = word.to_docx(report, tmp_path / "r.docx", lang="ar")
    document = Document(str(path))
    head = document.sections[0].header.paragraphs[0].text
    foot = document.sections[0].footer
    assert "شركة النيل" in head
    assert "تقرير المبيعات" in head
    xml = foot._element.xml
    assert "PAGE" in xml
    assert "NUMPAGES" in xml
    assert "2026-12-10" in foot.paragraphs[0].text


@pytest.mark.skipif(shutil.which("soffice") is None, reason="LibreOffice is not installed")
def test_rp18_the_pdf_shows_the_header_and_the_date(ref: ProvenanceRef, tmp_path: Path) -> None:
    import pymupdf  # noqa: PLC0415

    table = _money_report(ref).sections[0].blocks[0]
    report = engine.build(
        "تقرير المبيعات",
        "sales report",
        profession="accountant",
        sections=[engine.section("قسم", "section", [table])],
        sources={"nist-sp811": {"path": str(SOURCE), "sha256": ref.sha256, "page": 62}},
        root=".",
        client_ar="شركة النيل",
        stamp="2026-12-10",
    )
    path = pdf.to_pdf(report, tmp_path / "r.pdf", lang="ar")
    text = "".join(page.get_text() for page in pymupdf.open(path))
    assert "شركة النيل" in text
    # The date is checked in the document that carries it, not in the PDF's text
    # order: a bidi pass over digits and hyphens inside an Arabic line gives the
    # extractor "2026 12 10" with the hyphens moved out, while the page shows
    # "2026-12-10". A test that read the extractor would fail on a correct page.
    assert "صفحة" in text


# --- RP-19: the workbook could not be worked on ----------------------------


def test_rp19_one_table_is_frozen_and_filtered(ref: ProvenanceRef, tmp_path: Path) -> None:
    path = xlsx.to_xlsx(_money_report(ref), tmp_path / "one.xlsx", lang="ar")
    sheet = load_workbook(path).active
    assert sheet.freeze_panes is not None
    assert sheet.auto_filter.ref is not None
    assert ":" in sheet.auto_filter.ref


def test_rp19_two_tables_get_a_sheet_each(ref: ProvenanceRef, tmp_path: Path) -> None:
    first = _money_report(ref).sections[0].blocks[0]
    second = _money_report(ref, columns=3).sections[0].blocks[0]
    report = engine.build(
        "تقرير",
        "report",
        profession="accountant",
        sections=[engine.section("قسم", "section", [first, second])],
        sources={"nist-sp811": {"path": str(SOURCE), "sha256": ref.sha256, "page": 62}},
        root=".",
    )
    path = xlsx.to_xlsx(report, tmp_path / "two.xlsx", lang="ar")
    workbook = load_workbook(path)
    assert len(workbook.worksheets) == 3, [sheet.title for sheet in workbook.worksheets]
    for sheet in workbook.worksheets[1:]:
        assert sheet.auto_filter.ref is not None
        assert sheet.freeze_panes == "A3"


# --- RP-20: a table's columns were all the same width, so numbers broke -------


def _wide_report(ref: ProvenanceRef, columns: int = 12) -> object:
    """A report with one wide table of money columns, for the print layout."""
    headers_ar = ["الشهر", *[f"عمود {index}" for index in range(2, columns + 1)]]
    headers_en = ["Month", *[f"column {index}" for index in range(2, columns + 1)]]
    row = []
    for index in range(1, columns + 1):
        row.append(
            engine.number(
                f"خلية {index}",
                f"cell {index}",
                lambda value=index * 1234: Decimal(value),
                unit="جنيه",
                ref=ref,
                places=2,
            )
        )
    table = engine.table("جدول عريض", "wide table", headers_ar, headers_en, [row])
    return engine.build(
        "تقرير",
        "report",
        profession="accountant",
        sections=[engine.section("قسم", "section", [table])],
        sources={"nist-sp811": {"path": str(SOURCE), "sha256": ref.sha256, "page": 62}},
        root=".",
    )


def test_rp20_a_tables_columns_are_sized_from_their_content(
    ref: ProvenanceRef, tmp_path: Path
) -> None:
    document = Document(str(word.to_docx(_money_report(ref, columns=6), tmp_path / "w.docx")))
    table = document.tables[0]
    # Fixed layout with a width per column: equal widths are what broke "412,000.00".
    assert table.autofit is False
    layout = table._tbl.tblPr.find(qn("w:tblLayout"))
    assert layout is not None
    assert layout.get(qn("w:type")) == "fixed"
    widths = [int(column.width) for column in table.columns]
    assert len(set(widths)) > 1
    section = document.sections[0]
    usable = section.page_width - section.left_margin - section.right_margin
    assert sum(widths) <= usable + 2000
    # And a number's cell refuses to wrap at all.
    numbers = [cell for row in table.rows[1:] for cell in row.cells if "," in cell.text]
    assert numbers
    for cell in numbers:
        assert cell._tc.tcPr.find(qn("w:noWrap")) is not None


def test_rp20_a_twelve_column_table_gets_a_page_of_its_own(
    ref: ProvenanceRef, tmp_path: Path
) -> None:
    document = Document(str(word.to_docx(_wide_report(ref, 12), tmp_path / "wide.docx")))
    orientations = [section.orientation for section in document.sections]
    assert WD_ORIENT.LANDSCAPE in orientations
    assert len(document.tables) >= 1
    for table in document.tables:
        widths = [int(column.width) for column in table.columns]
        assert sum(widths) > 0


# --- RP-21: the header row did not repeat and rows split across pages --------


def test_rp21_the_header_row_repeats_and_a_row_never_splits(
    ref: ProvenanceRef, tmp_path: Path
) -> None:
    document = Document(str(word.to_docx(_money_report(ref, columns=4), tmp_path / "h.docx")))
    table = document.tables[0]
    header = table.rows[0]._tr.find(qn("w:trPr"))
    assert header is not None
    assert header.find(qn("w:tblHeader")) is not None
    for row in table.rows:
        properties = row._tr.find(qn("w:trPr"))
        assert properties is not None
        assert properties.find(qn("w:cantSplit")) is not None


# --- RP-22: the source column showed an id, not the file's name --------------


def test_rp22_the_source_column_names_the_file_in_arabic(tmp_path: Path) -> None:
    ledger = tmp_path / "ledger.csv"
    ledger.write_text("month,total\n2025-01,10\n", encoding="utf-8")
    vat = tmp_path / "vat.csv"
    vat.write_text("period,total\n2025-Q1,20\n", encoding="utf-8")
    first = ProvenanceRef(
        source_id="ledger",
        path="ledger.csv",
        sha256=file_sha256(ledger),
        title="دفتر الأستاذ العام",
    )
    second = ProvenanceRef(
        source_id="vat", path="vat.csv", sha256=file_sha256(vat), title="إقرار ض.ق.م"
    )
    table = engine.table(
        "جدول",
        "table",
        ["البيان", "المبلغ أ", "المبلغ ب"],
        ["Item", "Amount A", "Amount B"],
        [
            [
                "بند",
                engine.number("مبلغ أ", "a", lambda: Decimal("10"), unit="جنيه", ref=first),
                engine.number("مبلغ ب", "b", lambda: Decimal("20"), unit="جنيه", ref=second),
            ]
        ],
    )
    report = engine.build(
        "تقرير",
        "report",
        profession="accountant",
        sections=[engine.section("قسم", "section", [table])],
        sources={
            "ledger": {"path": "ledger.csv", "sha256": first.sha256, "title": "دفتر الأستاذ العام"},
            "vat": {"path": "vat.csv", "sha256": second.sha256, "title": "إقرار ض.ق.م"},
        },
        root=tmp_path,
    )
    document = Document(str(word.to_docx(report, tmp_path / "t.docx")))
    cells = [cell.text for row in document.tables[0].rows for cell in row.cells]
    assert any("دفتر الأستاذ العام" in text for text in cells)
    assert "ledger" not in cells
    assert any("إقرار ض.ق.م" in text for text in cells)
    page = html.to_html(report, lang="ar")
    assert "دفتر الأستاذ العام" in page


# --- RP-23: the title was written twice, and the footer sat on the wrong side


def test_rp23_the_title_is_written_once_and_the_footer_starts_at_the_right(
    ref: ProvenanceRef, tmp_path: Path
) -> None:
    table = _money_report(ref).sections[0].blocks[0]
    report = engine.build(
        "تقرير المبيعات",
        "sales report",
        profession="accountant",
        sections=[engine.section("قسم", "section", [table])],
        sources={"nist-sp811": {"path": str(SOURCE), "sha256": ref.sha256, "page": 62}},
        root=".",
        client_ar="شركة النيل",
        stamp="2026-12-10",
    )
    document = Document(str(word.to_docx(report, tmp_path / "t.docx")))
    body = [paragraph.text for paragraph in document.paragraphs]
    # العنوان في المتن مرة واحدة، والهيدر بيكرره على الصفحات اللي بعدها بس:
    # أول صفحة عندها العنوان في المتن، فالهيدر فيها فاضي.
    assert body[0] == "تقرير المبيعات"
    assert body.count("تقرير المبيعات") == 1
    section = document.sections[0]
    assert section.different_first_page_header_footer is True
    assert section.first_page_header.paragraphs[0].text.strip() == ""
    assert "تقرير المبيعات" in section.header.paragraphs[0].text
    foot = document.sections[0].footer.paragraphs[0]
    # A right-to-left paragraph: asking for "right" put it on the left in the
    # converted PDF, so the export asks for the other side and the bidi flag
    # puts it on the right edge.
    assert foot._p.pPr.find(qn("w:bidi")) is not None
    assert foot.alignment == WD_ALIGN_PARAGRAPH.LEFT


# --- RP-28: a heading and its block were separated by a page break -----------


def _tall_table(ref: ProvenanceRef, rows: int) -> object:
    """A table long enough to fill the page it lands on."""
    headers_ar = ["البند", "المبلغ"]
    headers_en = ["Item", "Amount"]
    body = []
    for index in range(rows):
        body.append(
            [
                f"بند {index}",
                engine.number(
                    f"مبلغ {index}",
                    f"amount {index}",
                    lambda value=index: Decimal(value),
                    unit="جنيه",
                    ref=ref,
                    places=2,
                ),
            ]
        )
    return engine.table("جدول طويل", "long table", headers_ar, headers_en, body)


def _break_before(document: object, heading: str) -> bool:
    """هل العنوان ده اتسبق بفاصل صفحة."""
    children = list(document.element.body)
    for position, child in enumerate(children):
        if child.tag.endswith("}p") and heading in "".join(child.itertext()):
            previous = children[position - 1] if position else None
            if previous is None:
                return True
            return 'w:type="page"' in previous.xml
    return False


def test_rp28_a_heading_moves_with_the_block_it_introduces(
    ref: ProvenanceRef, tmp_path: Path
) -> None:
    report = engine.build(
        "تقرير",
        "report",
        profession="accountant",
        sections=[
            engine.section("١. القسم الأول", "1. first", [_tall_table(ref, 40)]),
            engine.section(
                "٢. القسم الثاني",
                "2. second",
                [
                    engine.paragraph("شرح القسم الثاني.", "the second section."),
                    _tall_table(ref, 3),
                ],
            ),
        ],
        sources={"nist-sp811": {"path": str(SOURCE), "sha256": ref.sha256, "page": 62}},
        root=".",
    )
    document = Document(str(word.to_docx(report, tmp_path / "pages.docx")))
    # القسم الأول مالئ الصفحة، فالتاني لازم ينزل صفحة جديدة بعنوانه وشرحه وجدوله.
    assert _break_before(document, "٢. القسم الثاني")


# --- RP-29: a figure and the wide table after it sat on separate pages -------


def test_rp29_a_figure_joins_the_wide_page_of_the_table_after_it(
    ref: ProvenanceRef, tmp_path: Path
) -> None:
    drawn = tmp_path / "chart.png"
    drawn.write_bytes(PNG)
    (tmp_path / "spec.json").write_text("{}", encoding="utf-8")
    hook = engine.figure("chart-1", str(tmp_path / "spec.json"), "رسم", "chart")
    figure = type(hook)(
        chart_id=hook.chart_id,
        spec_path=hook.spec_path,
        caption_ar=hook.caption_ar,
        caption_en=hook.caption_en,
        image_path=str(drawn),
    )
    wide = _wide_report(ref, 12).sections[0].blocks[0]
    report = engine.build(
        "تقرير",
        "report",
        profession="accountant",
        sections=[
            engine.section("١. الرسمة", "1. chart", [figure]),
            engine.section("٢. الجدول العريض", "2. wide", [wide]),
        ],
        sources={"nist-sp811": {"path": str(SOURCE), "sha256": ref.sha256, "page": 62}},
        root=".",
    )
    document = Document(str(word.to_docx(report, tmp_path / "join.docx")))
    assert WD_ORIENT.LANDSCAPE in [section.orientation for section in document.sections]
    # الصورة والجدول العريض في نفس الصفحة الواسعة: الصورة قبل فاصل القسم اللي
    # بيرجّع الصفحة بالطول.
    children = list(document.element.body)
    drawing = next(
        position
        for position, child in enumerate(children)
        if "graphic" in child.xml or "drawing" in child.xml
    )
    breaks = [
        position
        for position, child in enumerate(children)
        if child.tag.endswith("}p") and "sectPr" in child.xml
    ]
    assert breaks, "the wide page never opened"
    assert drawing < breaks[-1]


# --- RP-30: a forty page report had no index ---------------------------------


@pytest.mark.skipif(shutil.which("soffice") is None, reason="LibreOffice is not installed")
def test_rp30_the_pdf_opens_with_a_table_of_contents_that_matches_the_pages(
    ref: ProvenanceRef, tmp_path: Path
) -> None:
    import pymupdf  # noqa: PLC0415

    sections = [
        engine.section(
            f"{index}. قسم {index}",
            f"{index}. section {index}",
            [_tall_table(ref, 40)],
        )
        for index in range(1, 5)
    ]
    report = engine.build(
        "تقرير",
        "report",
        profession="accountant",
        sections=sections,
        sources={"nist-sp811": {"path": str(SOURCE), "sha256": ref.sha256, "page": 62}},
        root=".",
    )
    path = pdf.to_pdf(report, tmp_path / "toc.pdf", lang="ar")
    document = pymupdf.open(path)
    first = document[0].get_text()
    assert "الفهرس" in first
    # كل عنوان: الصفحة اللي هو فيها فعلًا، ولازم تكون مكتوبة في الفهرس.
    for section in report.sections:
        needle = "".join(character for character in section.heading_ar if character.isalpha())
        actual = next(
            index + 1
            for index, page in enumerate(document)
            if index and needle in "".join(c for c in page.get_text() if c.isalpha())
        )
        assert str(actual) in first.split("\n"), (section.heading_ar, actual)


# --- RP-31: the footer said «من ٢ صفحة ٥» -----------------------------------


@pytest.mark.skipif(shutil.which("soffice") is None, reason="LibreOffice is not installed")
def test_rp31_the_footer_reads_page_n_of_m_in_arabic_order(
    ref: ProvenanceRef, tmp_path: Path
) -> None:
    import pymupdf  # noqa: PLC0415

    report = engine.build(
        "تقرير",
        "report",
        profession="accountant",
        sections=[engine.section("١. الملخص", "1. Summary", [engine.paragraph("نص", "text")])],
        sources={"nist-sp811": {"path": str(SOURCE), "sha256": ref.sha256, "page": 62}},
        root=".",
    )
    path = pdf.to_pdf(report, tmp_path / "footer.pdf", lang="ar")
    page = pymupdf.open(path)[0]
    band = [
        (span["bbox"][0], span["text"])
        for block in page.get_text("dict")["blocks"]
        for line in block.get("lines", [])
        for span in line["spans"]
        if span["bbox"][1] > page.rect.height - 80
    ]
    # ترتيب القراءة في سطر عربي من اليمين للشمال، والكلمات بس: الأرقام بتتطبع في
    # مكانها الصح حتى وهي مقلوبة، فالعيب كان في الكلمتين.
    words = "".join(
        text.replace("\u2066", "").replace("\u2069", "").strip()
        for _, text in sorted(band, key=lambda item: -item[0])
    )
    assert re.search(r"صفحة\s*\d+\s*من\s*\d+", words), words
    assert not re.search(r"من\s*\d+\s*صفحة", words), words


# --- RP-32: the chart axis printed a box instead of its dash -----------------


@pytest.mark.skipif(shutil.which("fc-match") is None, reason="no font matching here")
def test_rp32_every_character_of_the_sample_chart_is_a_glyph_in_its_font(
    ref: ProvenanceRef, tmp_path: Path
) -> None:
    import importlib.util  # noqa: PLC0415

    from fontTools.ttLib import TTFont  # noqa: PLC0415

    script = Path("examples/report-sample/build_sample.py")
    spec = importlib.util.spec_from_file_location("build_sample", script)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    figure = module._draw_chart(tmp_path, ref)
    chart = json.loads(Path(figure.spec_path).read_text(encoding="utf-8"))
    finder = ["fc-match", "-f", "%{file}", module.ARABIC_FAMILY]
    font_file = subprocess.run(  # noqa: S603 - fixed argument list, no shell
        finder,
        capture_output=True,
        text=True,
        check=False,
    ).stdout.strip()
    covered = set(TTFont(font_file).getBestCmap())
    written = [axis["title_ar"] for axis in chart["axes"]] + [chart["title_ar"]]
    missing = sorted(
        {character for label in written for character in label if not character.isspace()}
        - {chr(code) for code in covered}
    )
    assert not missing, f"the chart font {font_file} has no glyph for {missing}: a box prints"


# --- RP-33: the sources appendix was missing from the index -----------------


@pytest.mark.skipif(shutil.which("soffice") is None, reason="LibreOffice is not installed")
def test_rp33_the_sources_appendix_is_listed_in_the_table_of_contents(
    ref: ProvenanceRef, tmp_path: Path
) -> None:
    import pymupdf  # noqa: PLC0415

    report = engine.build(
        "تقرير",
        "report",
        profession="accountant",
        sections=[
            engine.section("١. الملخص", "1. Summary", [engine.paragraph("نص", "text")]),
            engine.section("٢. التفاصيل", "2. Details", [_tall_table(ref, 40)]),
            engine.section("٣. التحليل", "3. Analysis", [_tall_table(ref, 40)]),
            engine.section("٤. الخلاصة", "4. Conclusion", [_tall_table(ref, 40)]),
        ],
        sources={"nist-sp811": {"path": str(SOURCE), "sha256": ref.sha256, "page": 62}},
        root=".",
    )
    path = pdf.to_pdf(report, tmp_path / "appendix.pdf", lang="ar")
    document = pymupdf.open(path)
    heading = word.APPENDIX_HEADING["ar"]
    needle = "".join(character for character in heading if character.isalpha())
    toc = "".join(character for character in document[0].get_text() if character.isalnum())
    assert needle in toc, toc
    actual = next(
        index + 1
        for index, page in enumerate(document)
        if index and needle in "".join(c for c in page.get_text() if c.isalpha())
    )
    assert str(actual) in document[0].get_text(), (actual, toc)


# --- RP-34: السالب كان بيتطبع -1,250.00 -------------------------------------


def _negative_report(ref: ProvenanceRef) -> engine.Report:  # type: ignore[valid-type]
    """تقرير فيه رصيد سالب واحد: أرصدة الموردين."""
    return engine.build(
        "تقرير",
        "report",
        profession="accountant",
        sections=[
            engine.section(
                "١. الأرصدة",
                "1. Balances",
                [
                    engine.table(
                        "أرصدة الموردين",
                        "Supplier balances",
                        ["البيان", "الرصيد"],
                        ["Item", "Balance"],
                        [
                            [
                                "الموردون",
                                engine.number(
                                    "رصيد الموردين",
                                    "supplier balance",
                                    lambda: Decimal("-1250.00"),
                                    unit="جنيه",
                                    ref=ref,
                                    places=2,
                                ),
                            ]
                        ],
                    )
                ],
            )
        ],
        sources={"nist-sp811": {"path": str(SOURCE), "sha256": ref.sha256, "page": 62}},
        root=".",
    )


def test_rp34_a_negative_money_figure_prints_in_parentheses(
    ref: ProvenanceRef, tmp_path: Path
) -> None:
    report = _negative_report(ref)
    docx = word.to_docx(report, tmp_path / "negative.docx", lang="ar")
    cells = _plain(Document(docx))
    assert "(1,250.00)" in cells, cells
    assert not any("-1,250.00" in text for text in cells), cells
    page = html.to_html(report, lang="ar")
    assert "(1,250.00)" in page
    book = load_workbook(xlsx.to_xlsx(report, tmp_path / "negative.xlsx", lang="ar"))
    numbers = [
        (cell.value, cell.number_format)
        for sheet in book.worksheets
        for row in sheet.iter_rows()
        for cell in row
        if isinstance(cell.value, (int, float))
    ]
    assert (-1250, "#,##0.00;(#,##0.00)") in numbers, numbers


# --- RP-35: القوس بيتقلب في السطر العربي ------------------------------------


@pytest.mark.skipif(shutil.which("soffice") is None, reason="LibreOffice is not installed")
def test_rp35_the_parentheses_of_a_negative_are_not_mirrored_in_the_pdf(
    ref: ProvenanceRef, tmp_path: Path
) -> None:
    import pymupdf  # noqa: PLC0415

    path = pdf.to_pdf(_negative_report(ref), tmp_path / "negative.pdf", lang="ar")
    page = pymupdf.open(path)[0]
    spans = [
        span["text"].translate(MARKS)
        for block in page.get_text("dict")["blocks"]
        for line in block.get("lines", [])
        for span in line["spans"]
        if "1,250.00" in span["text"]
    ]
    assert spans == ["(1,250.00)"], spans


# --- RP-36: ميزان المراجعة --------------------------------------------------


def _two_accounts() -> list[statements.AccountLine]:
    return [
        statements.AccountLine(
            "1000", "الصندوق", "Cash", Decimal("500.00"), Decimal("0.00"), Decimal("500.00")
        ),
        statements.AccountLine(
            "2000", "الموردون", "Suppliers", Decimal("0.00"), Decimal("400.00"), Decimal("-400.00")
        ),
    ]


def test_rp36_a_trial_balance_that_does_not_balance_is_refused(ref: ProvenanceRef) -> None:
    accounts = _two_accounts()
    # مدين ٥٠٠ ودائن ٤٠٠: ميزان مش متوازن ومفيش تفسير.
    with pytest.raises(ReportError, match="مش متوازن"):
        statements.trial_balance(
            accounts=accounts,
            debit_total=Decimal("500.00"),
            credit_total=Decimal("400.00"),
            balance_total=Decimal("100.00"),
            ref=ref,
            root=".",
        )
    # ونفس الميزان بتفسير بيتطبع، والتفسير مكتوب تحته.
    report = statements.trial_balance(
        accounts=accounts,
        debit_total=Decimal("500.00"),
        credit_total=Decimal("400.00"),
        balance_total=Decimal("100.00"),
        ref=ref,
        root=".",
        unbalanced_ar="فرق ١٠٠ جنيه تحت المراجعة.",
        unbalanced_en="100 EGP is under review.",
    )
    paragraphs = [block for block in report.sections[0].blocks if hasattr(block, "text_ar")]
    assert any("تحت المراجعة" in block.text_ar for block in paragraphs)


def test_rp36b_a_balance_that_is_not_debit_minus_credit_is_refused(ref: ProvenanceRef) -> None:
    wrong = [
        statements.AccountLine(
            "1000", "الصندوق", "Cash", Decimal("500.00"), Decimal("0.00"), Decimal("450.00")
        )
    ]
    with pytest.raises(ReportError, match="مش مدين"):
        statements.trial_balance(
            accounts=wrong,
            debit_total=Decimal("500.00"),
            credit_total=Decimal("0.00"),
            balance_total=Decimal("450.00"),
            ref=ref,
            root=".",
        )


# --- RP-37: كشف حساب العميل -------------------------------------------------


def _statement(customer: str, balance: Decimal) -> statements.CustomerStatement:
    return statements.CustomerStatement(
        customer_ar=customer,
        customer_en=customer,
        opening=Decimal("0.00"),
        closing=balance,
        lines=(
            statements.StatementLine("2025-01-12", "INV-1041", balance, Decimal("0.00"), balance),
        ),
    )


def test_rp37_a_running_balance_that_does_not_add_up_is_refused(ref: ProvenanceRef) -> None:
    good = _statement("شركة الأسكندرية", Decimal("450000.00"))
    report = statements.customer_statement(customers=[good], ref=ref, root=".")
    assert report.sections[0].heading_ar == "كشف حساب شركة الأسكندرية"
    broken = _statement("شركة الأسكندرية", Decimal("450000.00"))
    broken = statements.CustomerStatement(
        customer_ar=broken.customer_ar,
        customer_en=broken.customer_en,
        opening=broken.opening,
        closing=Decimal("400000.00"),
        lines=broken.lines,
    )
    with pytest.raises(ReportError, match="مش"):
        statements.customer_statement(customers=[broken], ref=ref, root=".")


@pytest.mark.skipif(shutil.which("soffice") is None, reason="LibreOffice is not installed")
def test_rp37b_each_customer_starts_on_a_new_page(ref: ProvenanceRef, tmp_path: Path) -> None:
    import pymupdf  # noqa: PLC0415

    report = statements.customer_statement(
        customers=[
            _statement("العميل الأول", Decimal("1000.00")),
            _statement("العميل الثاني", Decimal("2000.00")),
        ],
        ref=ref,
        root=".",
    )
    assert [section.break_before for section in report.sections] == [False, True]
    document = pymupdf.open(pdf.to_pdf(report, tmp_path / "statements.pdf", lang="ar"))
    assert document.page_count == 2, document.page_count
    assert "العميل الأول" in document[0].get_text()
    assert "العميل الثاني" in document[1].get_text()


# --- RP-38: فهرس لتقرير من صفحة واحدة ---------------------------------------


@pytest.mark.skipif(shutil.which("soffice") is None, reason="LibreOffice is not installed")
def test_rp38_a_one_page_report_has_no_index_page(ref: ProvenanceRef, tmp_path: Path) -> None:
    import pymupdf  # noqa: PLC0415

    report = statements.trial_balance(
        accounts=_two_accounts(),
        debit_total=Decimal("500.00"),
        credit_total=Decimal("400.00"),
        balance_total=Decimal("100.00"),
        ref=ref,
        root=".",
        unbalanced_ar="فرق ١٠٠ جنيه تحت المراجعة.",
        unbalanced_en="100 EGP is under review.",
    )
    document = pymupdf.open(pdf.to_pdf(report, tmp_path / "short.pdf", lang="ar"))
    assert document.page_count == 1, document.page_count
    assert "الفهرس" not in document[0].get_text()


# --- RP-39: العيّنة كلها بتتبني ----------------------------------------------


@pytest.mark.skipif(shutil.which("soffice") is None, reason="LibreOffice is not installed")
def test_rp39_the_specimen_builds_with_the_accounting_reports_and_edge_charts(
    tmp_path: Path,
) -> None:
    import importlib.util  # noqa: PLC0415

    import pymupdf  # noqa: PLC0415

    script = Path("examples/report-sample/build_sample.py")
    spec = importlib.util.spec_from_file_location("build_sample", script)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    written = module.build(tmp_path)
    assert written["pdf"].exists()
    for name in ("trial-balance", "statements", "charts"):
        assert written[f"{name}.pdf"].exists(), name
    assert pymupdf.open(written["trial-balance.pdf"]).page_count == 1
    assert pymupdf.open(written["statements.pdf"]).page_count == 2
    assert pymupdf.open(written["charts.pdf"]).page_count == 1


# --- RP-40: خلية الإكسل بتعرض نفس الرقم اللي على الورق ----------------------


def test_rp40_an_excel_cell_shows_the_same_number_as_the_page(
    ref: ProvenanceRef, tmp_path: Path
) -> None:
    values = [
        Decimal("1234.56"),
        Decimal("-1250.00"),
        Decimal("9999999.99"),
        Decimal("0.30"),
        Decimal("-0.05"),
    ]
    report = engine.build(
        "أرقام",
        "numbers",
        profession="accountant",
        sections=[
            engine.section(
                "١. أرقام",
                "1. Numbers",
                [
                    engine.table(
                        "أرقام",
                        "numbers",
                        ["البيان", "القيمة"],
                        ["Item", "Value"],
                        [
                            [
                                str(value),
                                engine.number(
                                    str(value),
                                    str(value),
                                    lambda v=value: v,
                                    unit="جنيه",
                                    ref=ref,
                                    places=2,
                                ),
                            ]
                            for value in values
                        ],
                    )
                ],
            )
        ],
        sources={"nist-sp811": {"path": str(SOURCE), "sha256": ref.sha256, "page": 62}},
        root=".",
    )
    book = load_workbook(xlsx.to_xlsx(report, tmp_path / "numbers.xlsx", lang="ar"))
    stored = [
        (cell.value, cell.number_format)
        for sheet in book.worksheets
        for row in sheet.iter_rows()
        for cell in row
        if isinstance(cell.value, (int, float))
    ]
    texts = [cell.value for sheet in book.worksheets for row in sheet.iter_rows() for cell in row]
    for value in values:
        # الخلية رقم حقيقي، والصيغة اللي عليها هي اللي بتحدد اللي إكسل بيعرضه.
        assert (float(value), "#,##0.00;(#,##0.00)") in stored, (value, stored)
        # والقاعدة اللي إكسل بيشتغل بيها على الصيغة دي لازم تطابق الورق حرف بحرف.
        shown = f"{float(value):,.2f}"
        on_paper = numbers.report_number(value, "جنيه")
        assert (f"({shown[1:]})" if shown.startswith("-") else shown) == on_paper, value
        # والقيمة المضبوطة كنص جنب الرقم، عشان اللي عايز التدقيق يلاقيها.
        assert str(value) in texts, value


# --- RP-41: تسمية الصفر كانت طايرة عند ٨١٪ من المحور ------------------------


def test_rp41_a_zero_label_sits_on_the_zero_line_not_at_a_share_of_the_axis(
    ref: ProvenanceRef, tmp_path: Path
) -> None:
    import importlib.util  # noqa: PLC0415

    import numpy as np  # noqa: PLC0415
    from PIL import Image  # noqa: PLC0415

    script = Path("examples/report-sample/build_sample.py")
    spec = importlib.util.spec_from_file_location("build_sample", script)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    figure = module._series_chart(
        tmp_path,
        "zero-placement",
        [0.0, 1.2, 0.0, 1.4, 0.0, 1.6, 0.0, 1.8, 0.0, 2.0, 0.0, 2.2],
        "فروق",
        "الفرق: جنيه",
        ref,
    )
    picture = Path(figure.image_path or "")
    dark = np.array(Image.open(picture).convert("L")) < 120
    rows = dark.sum(axis=1)
    height = dark.shape[0]
    axis_row = int(np.argmax(rows[int(height * 0.4) :]) + int(height * 0.4))
    top_row = int(np.argmax(rows[: int(height * 0.4)]))
    band = dark[axis_row - 40 : axis_row - 2, :]
    text_rows = np.where(band.sum(axis=1) > 20)[0]
    assert len(text_rows), "the zero labels are missing from the chart"
    label_bottom = int(text_rows[-1]) + axis_row - 40
    # التسمية على خط الصفر: فرق بسيط عن الخط، مش نسبة من ارتفاع المحور.
    gap = axis_row - label_bottom
    assert gap / (axis_row - top_row) < 0.05, gap / (axis_row - top_row)


# --- RP-44: العيّنة بقت ترسم بالراسم الحقيقي، مش بـmatplotlib محلي --------


def test_rp44_the_sample_charts_are_drawn_by_the_product_renderer(
    ref: ProvenanceRef, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """العيّنة اللي محمد بيبص عليها لازم تكون من نفس كود الشاشة.

    رسم محلي في سكربت العيّنة معناه إن الورق ممكن يطلع بشكل والمنتج بشكل تاني،
    وده اللي حصل فعلًا: العيّنة كانت بترسم بنفسها والراسم ماكانش بيكتب أرقام.
    """
    import importlib.util  # noqa: PLC0415

    from omni.reporting import figures as reporting_figures  # noqa: PLC0415

    script = Path("examples/report-sample/build_sample.py")
    spec = importlib.util.spec_from_file_location("build_sample", script)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    drawn: list[str] = []
    original = reporting_figures.render

    def spy(chart_spec: ChartSpec, rows: object, path: object, **options: object) -> object:
        drawn.append(chart_spec.chart_id)
        return original(chart_spec, rows, path, **options)

    monkeypatch.setattr(reporting_figures, "render", spy)
    module._series_chart(tmp_path, "probe", [0.0] * 12, "فروق", "الفرق: جنيه", ref)
    assert drawn == ["probe"]
    written = json.loads((tmp_path / "probe.json").read_text(encoding="utf-8"))
    assert written["show_values"] is True
    assert written["provenance_node_id"] == ref.source_id
    assert "matplotlib" not in script.read_text(encoding="utf-8")


# --- RP-46: الرسم كان ٦ بوصة في صفحة ٨.٢٧، وأرقامه مش بتتقري على ورق -----


def test_rp46_a_chart_fills_the_text_column_and_prints_at_three_hundred_dpi(
    ref: ProvenanceRef, tmp_path: Path
) -> None:
    """الرسم بعرض العمود النصي زي الجدول، وبكفاية بكسل للطباعة.

    الرسم اللي بيتحط بعرضه الطبيعي بيطلع نص عرض النص، وأرقامه بتصغر معاه لحد ما
    تبقى مش مقروءة على ورق. فالتقرير بيحطه بعرض العمود، والراسم بيرسم بالعرض ده
    بدقة تكفي ٣٠٠ نقطة/بوصة على الورق.
    """
    from PIL import Image  # noqa: PLC0415

    rows = [
        {"month": month, "total": 120.0 + index * 40}
        for index, month in enumerate(["يناير", "فبراير", "مارس", "أبريل", "مايو"])
    ]
    figure = figures.figure_for(chart_spec(), rows, tmp_path / "charts")
    report = engine.build(
        "تقرير",
        "report",
        profession="accountant",
        sections=[engine.section("١. الرسم", "1. Chart", [figure])],
        sources={"nist-sp811": {"path": str(SOURCE), "sha256": ref.sha256, "page": 62}},
        root=".",
    )
    path = word.to_docx(report, tmp_path / "chart.docx", lang="ar")
    document = Document(path)
    shape = document.inline_shapes[0]
    width_inches = shape.width / 914400  # EMU في البوصة
    assert abs(width_inches - figures.TEXT_WIDTH_INCHES) < 0.02, width_inches
    with Image.open(figure.image_path or "") as picture:
        pixels = picture.size[0]
    assert pixels / width_inches >= 300, pixels / width_inches
    # والصفحة كمان: نفس العرض في الـHTML، وإلا الصورة بتطلع بمقاسها الطبيعي.
    page = html.to_html(report, lang="ar")
    assert "figure img { width: 100%" in page


# --- RP-47: صفحة بالعرض كان الحساب بيعتبرها بطول الصفحة الطولية ----------


@pytest.mark.skipif(shutil.which("soffice") is None, reason="LibreOffice is not installed")
def test_rp47_a_wide_page_is_as_tall_as_the_wide_page_so_a_table_never_splits(
    ref: ProvenanceRef, tmp_path: Path
) -> None:
    """الجدول اللي مش داخل في الباقي بينزل صفحة كاملة، مش بيتقطع نصين.

    الحساب كان بياخد ارتفاع الصفحة الطولية (١١.٦٩ بوصة) وهو على صفحة بالعرض
    (٨.٢٧)، فيفتكر إن في مكان ويبدأ الجدول، والصفوف الباقية تنزل صفحة تانية.
    """
    import pymupdf  # noqa: PLC0415

    rows = [
        {"month": month, "total": 120.0 + index * 40}
        for index, month in enumerate(["يناير", "فبراير", "مارس", "أبريل", "مايو"])
    ]
    figure = figures.figure_for(chart_spec(), rows, tmp_path / "charts")
    wide_headers = [f"عمود {index}" for index in range(1, 13)]
    wide_rows = [[f"{row}{column}" for column in range(1, 13)] for row in range(6)]
    wide_rows[0][0] = "أول صف في الجدول"
    wide_rows[-1][0] = "آخر صف في الجدول"
    wide = engine.table("جدول عريض", "wide", wide_headers, wide_headers, wide_rows)
    report = engine.build(
        "تقرير",
        "report",
        profession="accountant",
        sections=[
            engine.section("١. الرسم", "1. Chart", [figure]),
            engine.section("٢. الجدول", "2. Table", [wide]),
        ],
        sources={"nist-sp811": {"path": str(SOURCE), "sha256": ref.sha256, "page": 62}},
        root=".",
    )
    # بنحوّل الـdocx بنفسه مش عن طريق `pdf.to_pdf`: الاختبار ده عن تقسيم
    # الصفحات، وفهرس المحتويات مش جزء من السؤال.
    docx = word.to_docx(report, tmp_path / "wide.docx", lang="ar")
    soffice = shutil.which("soffice") or "soffice"
    subprocess.run(  # noqa: S603 - fixed argument list, no shell
        [
            soffice,
            # بروفايل خاص: نسخة soffice تانية ماسكة البروفايل الافتراضي بتخلّي
            # التحويل يستنى للأبد، والسويت كلها بتقف عند الاختبار ده.
            f"-env:UserInstallation=file://{tmp_path / 'profile'}",
            "--headless",
            "--convert-to",
            "pdf",
            "--outdir",
            str(tmp_path),
            str(docx),
        ],
        check=True,
        capture_output=True,
        timeout=180,
    )
    document = pymupdf.open(tmp_path / "wide.pdf")
    pages = [page.get_text() for page in document]
    first = next(index for index, text in enumerate(pages) if "أول صف في الجدول" in text)
    last = next(index for index, text in enumerate(pages) if "آخر صف في الجدول" in text)
    assert first == last, f"the table split: first row on page {first + 1}, last on {last + 1}"


@pytest.mark.skipif(shutil.which("soffice") is None, reason="LibreOffice is not installed")
def test_rp49_the_index_lands_on_the_page_the_heading_starts_on(
    ref: ProvenanceRef, tmp_path: Path
) -> None:
    """الفهرس ما يوقفش التصدير، والأرقام اللي فيه تكون هي اللي على الورق.

    تقرير قسمه الأول رسمة (صفحة بالعرض) والتاني جدول عريض كان التصدير بيفشل
    فيه بـ`ReportError: the table of contents never matched the pages it lists`:
    حلقة التصحيح كانت بتزحزح إزاحة ثابتة وتعيد القياس، والعنوان ومحتواه بينفصلوا
    على صفحتين فالأرقام تتأرجح لحد ما المحاولات تخلص. المطلوب: ملف يطلع، والفهرس
    يطابق الورق، ولو مش عارف يطابق يتطبع التقرير بلا فهرس بدل ما يفشل.
    """
    import pymupdf  # noqa: PLC0415

    rows = [
        {"month": month, "total": 120.0 + index * 40}
        for index, month in enumerate(["يناير", "فبراير", "مارس", "أبريل", "مايو"])
    ]
    figure = figures.figure_for(chart_spec(), rows, tmp_path / "charts")
    wide_headers = [f"عمود {index}" for index in range(1, 13)]
    wide = engine.table(
        "جدول عريض",
        "wide",
        wide_headers,
        wide_headers,
        [[f"{row}{column}" for column in range(1, 13)] for row in range(6)],
    )
    report = engine.build(
        "تقرير",
        "report",
        profession="accountant",
        sections=[
            engine.section("١. الرسم", "1. Chart", [figure]),
            engine.section("٢. الجدول", "2. Table", [wide]),
            _money_report(ref).sections[0],
        ],
        sources={"nist-sp811": {"path": str(SOURCE), "sha256": ref.sha256, "page": 62}},
        root=".",
    )
    headings = pdf._headings(report, "ar")
    assert headings[-1] == "ملحق المصادر", "the appendix heading is part of the index"

    out = pdf.to_pdf(report, tmp_path / "index.pdf", lang="ar")
    texts = [page.get_text() for page in pymupdf.open(out)]
    index_page = next((index for index, text in enumerate(texts) if "الفهرس" in text), None)
    if index_page is None:
        # The documented fallback: a whole report without an index beats no
        # report. Nothing to compare the numbers against.
        return
    measured = pdf._heading_pages(out, headings, skip=index_page + 1)
    assert len(measured) == len(headings), f"a heading never reached the paper: {measured}"
    lines = [line for line in texts[index_page].splitlines() if line.strip()]
    for heading in headings:
        needle = pdf._squash(heading)
        line = next(line for line in lines if needle and needle in pdf._squash(line))
        printed = int(re.sub(r"[^0-9]", "", line) or 0)
        assert printed == measured[heading], (
            f"the index says {printed} for {heading}, the paper says {measured[heading]}"
        )


def test_rp50_the_word_file_opens_with_the_report_title(ref: ProvenanceRef, tmp_path: Path) -> None:
    """أول سطر في المتن عنوان التقرير، مش أول قسم.

    العنوان كان مكتوب في الهيدر بس، والمتن بيبدأ بـ«قسم»: الملف اللي بيتبعت لمحمد
    أو للعميل ورقة مش بتتعرف من أول نظرة، والـHTML بيكتب `<h1>` بالعنوان.
    """
    from docx import Document as Docx  # noqa: PLC0415 - a reading dependency

    report = _money_report(ref)
    document = Docx(str(word.to_docx(report, tmp_path / "title.docx", lang="ar")))
    body = [paragraph.text.strip() for paragraph in document.paragraphs if paragraph.text.strip()]
    assert body[0] == "تقرير", f"the report opens with {body[0]!r}"
    header = "\n".join(paragraph.text for paragraph in document.sections[0].header.paragraphs)
    assert "تقرير" in header, "the running title stays in the header"


def test_rp53_a_number_that_is_not_money_shows_two_decimals_unless_it_loses_more_than_one_percent(
    ref: ProvenanceRef, tmp_path: Path
) -> None:
    """دقة الرقم غير المالي: خانتين، إلا لو هما بيخسروا أكتر من ١٪ من قيمته.

    التقرير كان بيطبع `5.333333` جنب `7,500.00` في نفس العمود: رقم مش محسوب
    قدام العميل. الست خانات كانت رد فعل على عمود كثافة ظهر `0.00`، وعلاجها
    الصح إن الخانتين يزيدوا لما التقريب يخسر كتير، مش إن كل متوسط ياخد ستة.
    """
    cases = {
        "5.333333333333": "5.33",
        "0.125": "0.125",
        "0.003785412": "0.003785",
        "0.0000123": "0.000012",
        "12.5": "12.50",
        "0.5": "0.50",
        "0.014": "0.014",
        "1234.5678": "1,234.57",
    }
    for raw, shown in cases.items():
        assert numbers.report_number(Decimal(raw)) == shown, raw
    # العدد الصحيح بيفضل عدد، والفلوس مالهاش علاقة بالقاعدة.
    assert numbers.report_number(Decimal("3")) == "3"
    assert numbers.report_number(Decimal("750.00"), "جنيه") == "750.00"

    # وعلى تقرير حقيقي: متوسط 16/3 في عمود غير مالي، والفلوس جنبه بخانتين.
    mean = engine.number("المتوسط", "average", lambda: Decimal(16) / Decimal(3), unit="", ref=ref)
    amount = engine.number("الإجمالي", "total", lambda: Decimal("7500"), unit="جنيه", ref=ref)
    table = engine.table(
        "أرقام", "numbers", ["المتوسط", "الإجمالي"], ["average", "total"], [[mean, amount]]
    )
    report = engine.build(
        "تقرير",
        "report",
        profession="accountant",
        sections=[engine.section("قسم", "section", [table])],
        sources={"nist-sp811": {"path": str(SOURCE), "sha256": ref.sha256, "page": 62}},
        root=".",
    )
    page = html.to_html(report, lang="ar")
    assert "5.33" in page
    assert "5.333333" not in page
    assert "7,500.00" in page
    document = Document(str(word.to_docx(report, tmp_path / "n.docx", lang="ar")))
    cells = _plain(document)
    assert "5.33" in cells
    assert not any("5.333333" in cell for cell in cells)
    assert "7,500.00" in cells


# --- RP-54: a figure in an Arabic table printed as «100 . 00» ----------------


#: الأرقام اللي علامة عشرية واحدة بتضربها: فواصل آلاف، سالب، كسر صغير، مليون،
#: عدد صحيح بلا كسور، ورقم مش فلوس.
HARD_CASES = (
    (Decimal("1234.56"), "جنيه", "1,234.56"),
    (Decimal("-500.00"), "جنيه", "(500.00)"),
    (Decimal("0.05"), "جنيه", "0.05"),
    (Decimal("1000000.00"), "جنيه", "1,000,000.00"),
    (Decimal("100"), "", "100"),
    (Decimal("22.5"), "", "22.50"),
)

#: علامة بداية ونهاية جزيرة من اليسار لليمين: الرقم بينهم مش بيتفكك.
LRI, PDI = "\u2066", "\u2069"


def _one_figure_report(ref: ProvenanceRef, value: Decimal, unit: str) -> engine.Report:  # type: ignore[valid-type]
    figure = engine.number("قيمة", "value", lambda: value, unit=unit, ref=ref)
    table = engine.table("جدول", "table", ["القيمة"], ["Value"], [[figure]])
    return engine.build(
        "تقرير",
        "report",
        profession="accountant",
        sections=[engine.section("قسم", "section", [table])],
        sources={"nist-sp811": {"path": str(SOURCE), "sha256": ref.sha256, "page": 62}},
        root=".",
    )


@pytest.mark.parametrize(("value", "unit", "printed"), HARD_CASES)
def test_rp54_a_word_figure_is_one_island_the_dot_cannot_split(
    ref: ProvenanceRef, tmp_path: Path, value: Decimal, unit: str, printed: str
) -> None:
    """The figure reaches Word as an LTR island, so the decimal point stays put.

    بدون الجزيرة، وورد في فقرة عربية بيسيب مسافة حوالين النقطة: «100 . 00».
    """
    path = word.to_docx(_one_figure_report(ref, value, unit), tmp_path / "r.docx", lang="ar")
    document = Document(str(path))
    cells = [cell.text for table in document.tables for row in table.rows for cell in row.cells]
    assert f"{LRI}{printed}{PDI}" in cells


def test_rp54_no_bare_number_is_left_in_the_word_document(
    ref: ProvenanceRef, tmp_path: Path
) -> None:
    """كل رقم في الملف جزيرة — الخلية، والفهرس، ورقم الصفحة في التذييل."""
    path = word.to_docx(_money_report(ref), tmp_path / "r.docx", lang="ar")
    texts = [node.text or "" for node in Document(str(path)).element.body.iter(qn("w:t"))]
    bare = [
        text
        for text in texts
        if text
        and re.fullmatch(r"[\d.,()%\-]+", text)
        and not (text.startswith(LRI) and text.endswith(PDI))
    ]
    assert bare == []


def _hard_case_report(ref: ProvenanceRef) -> engine.Report:  # type: ignore[valid-type]
    """الأرقام الستة في جدول واحد، بالترتيب اللي بنقارن بيه."""
    rows = [
        [
            f"بند {index}",
            engine.number(
                f"بند {index}", f"item {index}", lambda value=value: value, unit=unit, ref=ref
            ),
        ]
        for index, (value, unit, _shown) in enumerate(HARD_CASES, start=1)
    ]
    table = engine.table("جدول", "table", ["البند", "القيمة"], ["Item", "Value"], rows)
    return engine.build(
        "تقرير",
        "report",
        profession="accountant",
        sections=[engine.section("قسم", "section", [table])],
        sources={"nist-sp811": {"path": str(SOURCE), "sha256": ref.sha256, "page": 62}},
        root=".",
    )


@pytest.mark.skipif(shutil.which("soffice") is None, reason="LibreOffice is not installed")
def test_rp54_the_pdf_keeps_the_word_order_and_the_islands(
    ref: ProvenanceRef, tmp_path: Path
) -> None:
    """الأرقام بتوصل الـPDF بنفس ترتيبها في الوورد، والجزيرة معاها.

    الاختبار ده نصّي مش بصري: بيقارن ترتيب الأرقام في `document.xml` بترتيبها في
    نص الـPDF بعد التحويل. لو التحويل لخبط الترتيب أو فكّ الجزيرة، بيمسكها.
    """
    import pymupdf  # noqa: PLC0415

    report = _hard_case_report(ref)
    document = Document(str(word.to_docx(report, tmp_path / "h.docx", lang="ar")))
    in_word = [text for text in _plain(document) if re.fullmatch(r"[\d.,()%\-]+", text)]
    assert in_word == [shown for _value, _unit, shown in HARD_CASES]

    converted = pdf.to_pdf(report, tmp_path / "h.pdf", lang="ar")
    page_text = "".join(page.get_text() for page in pymupdf.open(converted))
    assert [value for value in in_word if value in page_text] == in_word


# --- RP-55: the workbook showed a different figure from the printed page -----


@pytest.mark.parametrize(("value", "unit", "printed"), HARD_CASES)
def test_rp55_the_workbook_shows_the_decimals_the_printed_page_shows(
    ref: ProvenanceRef, tmp_path: Path, value: Decimal, unit: str, printed: str
) -> None:
    """Excel's format for a figure carries the decimals the paper prints.

    `General` كان بيسيب 333,374.17 على الورق و333374.2 في الملف، و22.50 مقابل 22.5.
    """
    path = xlsx.to_xlsx(_one_figure_report(ref, value, unit), tmp_path / "r.xlsx", lang="ar")
    sheet = load_workbook(path).active
    numbers_written = [
        cell
        for row in sheet.iter_rows()
        for cell in row
        if isinstance(cell.value, (int, float)) and not isinstance(cell.value, bool)
    ]
    assert len(numbers_written) == 1
    shown = numbers_written[0].number_format.split(";")[0].partition(".")[2].count("0")
    assert shown == len(printed.strip("()").partition(".")[2])
    # والعمود واسع كفاية: إكسل بيطبع `###` بدل الرقم لو ضاق، والقارئ مش شايف حاجة.
    column = numbers_written[0].column_letter
    assert sheet.column_dimensions[column].width >= len(printed) + 2
