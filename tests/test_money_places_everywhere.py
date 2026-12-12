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
import pytest
from docx import Document

from omni.reporting import engine, html, word, xlsx
from omni.reporting.model import NumberCell, Report
from omni.reporting.pdf_arabic import _format_cell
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
    from omni.commercial import guards  # noqa: PLC0415 - the gate loads when a file is written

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
