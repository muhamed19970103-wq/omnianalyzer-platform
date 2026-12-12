"""خانات العملة على كل سطح: الجدول على الشاشة، HTML، Word، إكسل، والـPDF العربي.

الين كان بيطلع «1,234.00» في الورد وHTML لأن `money_column_places` كانت بتاخد
`max(widest, money_places("JPY"))` و`shown_places(money=True)` بيرجّع ٢ دايمًا،
فـ`max(2, 0)` = ٢. والـPDF العربي كان بيطبع اسم الخانة الداخلي جوه القيمة
والرقم خام: «a1 1000.5 جنيه» بدل «1,000.50».
"""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import openpyxl
import pymupdf
import pytest
from docx import Document
from fontTools.ttLib import TTFont as FontFile

from omni.commercial import guards
from omni.reporting import engine, html, word, xlsx
from omni.reporting.model import NumberCell, Report
from omni.reporting.numbers import money_column_places
from omni.reporting.pdf_arabic import (
    FONT_DIR,
    _column_places,
    _format_cell,
    write_arabic_report,
)
from omni.reporting.provenance import ProvenanceRef, file_sha256
from omni.ui.components.data_table import Column, _number_in

SOURCE = Path("docs/sources/nist-sp811-2008.pdf")


def _ref() -> ProvenanceRef:
    return ProvenanceRef(
        source_id="nist-sp811",
        path=str(SOURCE),
        sha256=file_sha256(SOURCE),
        page=62,
    )


def _report() -> Report:
    """تلات جداول، كل واحد بعملة واحدة — زي التقارير الحقيقية.

    عمود واحد فيه تلات عملات مش حالة بيعيشها محمد، وخانات العمود بتتحسب من
    عملته: العمود هو اللي بيحاذي، مش الخلية.
    """
    ref = _ref()
    tables = [
        engine.table(
            "الين",
            "yen",
            ["البند", "القيمة"],
            ["Item", "Value"],
            [["الين", engine.number("الين", "yen", lambda: Decimal("1234"), unit="JPY", ref=ref)]],
        ),
        engine.table(
            "الدينار",
            "dinar",
            ["البند", "القيمة"],
            ["Item", "Value"],
            [
                [
                    "الدينار",
                    engine.number(
                        "الدينار", "dinar", lambda: Decimal("1234.567"), unit="KWD", ref=ref
                    ),
                ]
            ],
        ),
        engine.table(
            "الجنيه",
            "pound",
            ["البند", "القيمة"],
            ["Item", "Value"],
            [
                [
                    "الجنيه",
                    engine.number(
                        "الجنيه", "pound", lambda: Decimal("1234.5"), unit="EGP", ref=ref
                    ),
                ]
            ],
        ),
    ]
    section = engine.section("قسم", "section", tables)
    return engine.build(
        "تقرير",
        "report",
        profession="engineer",
        sections=[section],
        sources={ref.source_id: {"path": str(SOURCE), "sha256": ref.sha256, "page": 62}},
        root=".",
    )


def test_a_yen_column_in_a_report_table_shows_no_decimals(tmp_path: Path) -> None:
    """الين في جدول التقرير «1,234» — زي الشاشة، مش «1,234.00»."""
    page = html.to_html(_report())
    assert "1,234" in page
    assert "1,234.00" not in page
    # الدينار والجنيه في التقرير نفسه لازم يفضلوا بخاناتهم.
    assert "1,234.567" in page
    assert "1,234.50" in page

    written = word.to_docx(_report(), tmp_path / "report.docx")
    texts = [
        cell.text.strip("\u2066\u2069\u200e\u200f")
        for table in Document(str(written)).tables
        for row in table.rows
        for cell in row.cells
    ]
    assert "1,234" in texts
    assert "1,234.00" not in texts


def test_a_kwd_amount_in_the_excel_report_keeps_three_places(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """تقرير الإكسل: الدينار بخاناته التلاتة والين بلا خانات، والجنيه بخانتين."""
    monkeypatch.setattr(guards, "require_export", lambda: None)
    path = xlsx.to_xlsx(_report(), tmp_path / "report.xlsx")
    formats = {
        cell.number_format
        for sheet in openpyxl.load_workbook(path).worksheets
        for row in sheet.iter_rows()
        for cell in row
        if isinstance(cell.value, (int, float))
    }
    assert "#,##0.000;(#,##0.000)" in formats
    assert "#,##0;(#,##0)" in formats
    assert "#,##0.00;(#,##0.00)" in formats


def test_a_kwd_cell_on_the_screen_table_shows_three_places() -> None:
    """الجدول على الشاشة بياخد خانات عملته، مش خانتين محبوسين."""
    dinar = Column(key="amount", title="المبلغ", kind="number", money=True, unit="KWD")
    assert _number_in(dinar, Decimal("1234.567")) == "1,234.567"

    yen = Column(key="amount", title="المبلغ", kind="number", money=True, unit="JPY")
    assert _number_in(yen, Decimal("1234")) == "1,234"

    pound = Column(key="amount", title="المبلغ", kind="number", money=True, unit="EGP")
    assert _number_in(pound, Decimal("1234.5")) == "1,234.50"


def test_the_arabic_pdf_cell_prints_the_figure_not_the_label() -> None:
    """خانة الـPDF: القيمة لوحدها، بفواصل الآلاف، وبخانات العملة، والسالب بين قوسين."""
    ref = _ref()
    pound = NumberCell(label_ar="a1", label_en="a1", value=Decimal("1000.5"), unit="EGP", ref=ref)
    assert _format_cell(pound) == "1,000.50"

    negative = NumberCell(
        label_ar="b1", label_en="b1", value=Decimal("-250.25"), unit="EGP", ref=ref
    )
    assert _format_cell(negative) == "(250.25)"

    dinar = NumberCell(
        label_ar="مبلغ", label_en="amount", value=Decimal("1234.567"), unit="KWD", ref=ref
    )
    assert _format_cell(dinar) == "1,234.567"
    assert "مبلغ" not in _format_cell(dinar)


def test_a_fractional_yen_amount_rounds_to_whole_yen_everywhere(tmp_path: Path) -> None:
    """مبلغ ين كسري (زي اللي جاي من تحويل عملة): «1,235» في الورد وHTML، مش «1,234.57»."""
    assert money_column_places([Decimal("1234.567")], money=True, unit="JPY") == 0
    assert money_column_places([Decimal("1234.567")], money=True, unit="KWD") == 3
    assert money_column_places([Decimal("1234.567")], money=True, unit="EGP") == 2

    report = _one_currency_report("JPY", Decimal("1234.567"))
    page = html.to_html(report)
    assert "1,235" in page
    assert "1,234.57" not in page
    written = word.to_docx(report, tmp_path / "yen.docx")
    texts = [
        cell.text.strip("\u2066\u2069\u200e\u200f")
        for table in Document(str(written)).tables
        for row in table.rows
        for cell in row.cells
    ]
    assert "1,235" in texts
    assert "1,234.57" not in texts


def _one_currency_report(unit: str, value: Decimal) -> Report:
    """تقرير بجدول واحد وعملة واحدة، عشان خانات العمود تتقاس عليها."""
    ref = _ref()
    table = engine.table(
        unit,
        unit,
        ["البند", "القيمة"],
        ["Item", "Value"],
        [["بند", engine.number("بند", "item", lambda: value, unit=unit, ref=ref)]],
    )
    section = engine.section("قسم", "section", [table])
    return engine.build(
        "تقرير",
        "report",
        profession="engineer",
        sections=[section],
        sources={ref.source_id: {"path": str(SOURCE), "sha256": ref.sha256, "page": 62}},
        root=".",
    )


def test_a_negative_number_in_the_pdf_keeps_its_sign_on_the_left() -> None:
    """الرقم السالب في الـPDF: `-3,250.25` بلا حرف تحكم، والخط بيرسمه.

    قبل كده كان `\u200e` قبل الإشارة، والخط مالوش شكل للحرف ده فالصفحة كانت
    بتطلع «▯-3,250.25». الخانة الرقمية بقت ما تعديش على `display()` أصلاً.
    """
    ref = _ref()
    difference = NumberCell(
        label_ar="الفرق", label_en="difference", value=Decimal("-3250.25"), unit="-", ref=ref
    )
    assert _format_cell(difference) == "-3,250.25"
    assert not any(
        ord(character) < 32 or character == "\u200e" for character in _format_cell(difference)
    )


def test_the_pdf_table_uses_one_places_count_for_the_whole_column() -> None:
    """جدول ض.ق.م في الـPDF: خانتين موحّدين للعمود، زي الورد بالحرف."""
    ref = _ref()
    rows = [
        [
            NumberCell(label_ar="أ", label_en="a", value=Decimal("1250000"), unit="EGP", ref=ref),
            NumberCell(
                label_ar="ب", label_en="b", value=Decimal("1249875.50"), unit="EGP", ref=ref
            ),
            NumberCell(label_ar="ج", label_en="c", value=Decimal("0"), unit="EGP", ref=ref),
        ]
    ]
    assert _column_places(rows, 3) == [2, 2, 2]
    assert [_format_cell(cell, 2) for cell in rows[0]] == ["1,250,000.00", "1,249,875.50", "0.00"]


def test_a_text_cell_that_starts_with_an_equals_sign_stays_text(tmp_path: Path) -> None:
    """عمود اسمه بيبدأ بـ`=` بيتكتب نص، مش صيغة حيّة في إكسل (S8)."""
    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setattr(guards, "require_export", lambda: None)
    ref = _ref()
    table = engine.table(
        "أسماء",
        "names",
        ["البند", "القيمة"],
        ["Item", "Value"],
        [
            ["=1+1", engine.number("قيمة", "value", lambda: Decimal("5"), unit="EGP", ref=ref)],
            [
                "=cmd|'/c calc'!A1",
                engine.number("قيمة2", "value2", lambda: Decimal("6"), unit="EGP", ref=ref),
            ],
        ],
    )
    section = engine.section("قسم", "section", [table])
    report = engine.build(
        "تقرير",
        "report",
        profession="engineer",
        sections=[section],
        sources={ref.source_id: {"path": str(SOURCE), "sha256": ref.sha256, "page": 62}},
        root=".",
    )
    path = xlsx.to_xlsx(report, tmp_path / "names.xlsx")
    cells = [
        cell
        for sheet in openpyxl.load_workbook(path).worksheets
        for row in sheet.iter_rows()
        for cell in row
        if isinstance(cell.value, str) and cell.value.startswith("=")
    ]
    assert cells, "the text cells should be in the workbook"
    assert all(cell.data_type == "s" for cell in cells), [(c.value, c.data_type) for c in cells]


def _number_report(unit: str, value: Decimal, label: str = "الفرق") -> Report:
    """تقرير فيه جدول بعمود رقمي واحد، عشان نكتبه PDF ونقرا الورق."""
    ref = _ref()
    table = engine.table(
        "أرقام",
        "numbers",
        ["البند", label],
        ["Item", "Difference"],
        [["بند", engine.number(label, "difference", lambda: value, unit=unit, ref=ref)]],
    )
    section = engine.section("قسم", "section", [table])
    return engine.build(
        "تقرير",
        "report",
        profession="engineer",
        sections=[section],
        sources={ref.source_id: {"path": str(SOURCE), "sha256": ref.sha256, "page": 62}},
        root=".",
    )


def _pdf_text(path: Path) -> tuple[str, list[str]]:
    """نص الصفحات، وكل حرف ات رسم فعلًا (من rawdict)."""
    document = pymupdf.open(path)
    text = "\n".join(page.get_text() for page in document)
    drawn: list[str] = []
    for page in document:
        for block in page.get_text("rawdict")["blocks"]:
            for line in block.get("lines", []):
                for span in line.get("spans", []):
                    for character in span.get("chars", []):
                        drawn.append(character["c"])
    return text, drawn


def test_a_negative_figure_in_the_pdf_is_drawn_without_a_box(tmp_path: Path) -> None:
    """الرقم السالب في PDF: `-3,250.25` على الورق، ومفيش مربع فاضي (R25)."""
    path = tmp_path / "difference.pdf"
    write_arabic_report(_number_report("-", Decimal("-3250.25")), path)
    text, drawn = _pdf_text(path)
    assert "-3,250.25" in text, text
    assert "\u200e" not in text
    assert "\x00" not in drawn
    assert "\ufffd" not in drawn


def test_every_character_the_pdf_draws_is_a_glyph_in_its_font(tmp_path: Path) -> None:
    """كل حرف بيترسم في الـPDF موجود في cmap الخط المسجّل — أي حرف تاني بيطلع مربع."""
    path = tmp_path / "coverage.pdf"
    write_arabic_report(_number_report("-", Decimal("-3250.25")), path)
    _text, drawn = _pdf_text(path)
    covered: set[str] = set()
    for name in ("IBMPlexSansArabic-Regular.ttf", "IBMPlexSansArabic-SemiBold.ttf"):
        font = FontFile(FONT_DIR / name)
        covered.update(chr(code) for code in font.getBestCmap())
    missing = sorted({character for character in drawn if character not in covered})
    assert missing == [], f"characters with no glyph: {[hex(ord(c)) for c in missing]}"
