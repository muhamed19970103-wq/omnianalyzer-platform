"""One test per defect closed in the reporting and export layer.

Each test names the item it closes, and each one failed before its fix. The
codes are the ones INTEGRATION.md lists under «دفعة ٣٣».
"""

from __future__ import annotations

import base64
import re
import shutil
import tempfile
import threading
import time
from decimal import Decimal
from pathlib import Path

import duckdb
import pandas as pd
import pytest
from docx import Document
from docx.shared import Pt
from openpyxl import load_workbook

from omni.reporting import background, design, engine, html, pdf, provenance, word, xlsx
from omni.reporting.model import ReportError
from omni.reporting.provenance import ProvenanceRef, file_sha256
from omni.reporting.table_report import build_from_table, write_report
from omni.reporting.templates import PROFESSIONS
from omni.storage import xlsx_direct as direct

SOURCE = Path("docs/sources/nist-sp811-2008.pdf")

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


def test_rp01_the_html_shows_a_derived_figure_as_its_formula(ref: ProvenanceRef) -> None:
    page = html.to_html(_money_report(ref), lang="ar")
    assert "FormulaCell(" not in page
    # The two inputs are in column A, rows 2 and 3, so the rule reads =A2 + A3.
    assert 'dir="ltr">=A2 + A3</span>' in page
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
    cells = [cell.text for row in document.tables[0].rows for cell in row.cells]
    assert "=A2 + A3" in cells
    assert "=B2 + B3" not in cells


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
    _ = ref
    drawn = tmp_path / "chart.png"
    drawn.write_bytes(PNG)
    figure = engine.figure("chart-1", "chart-1.json", "رسم", "chart")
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
