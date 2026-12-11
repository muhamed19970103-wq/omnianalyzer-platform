"""زرار «تصدير تقرير»: من الشاشة لملف وورد فيه عربي وأرقام الجدول.

الاختبار بيمشي من النافذة الكاملة زي ما محمد بيشتغل: جدول مفتوح، زرار في الشريط،
اختيار القالب، وحفظ. وبيقرا الملف الناتج نفسه — النص العربي والأرقام لازم يكونوا
جواه، مش بس إن الملف اتعمل.
"""

from __future__ import annotations

import os
from pathlib import Path

import docx
import duckdb
import pandas as pd
import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QFileDialog

from omni.reporting.templates import PROFESSIONS
from omni.ui.app import create_app, main_window
from omni.ui.grid import DuckTableModel
from omni.ui.shell import controller


@pytest.fixture(scope="module", autouse=True)
def app():
    """تطبيق واحد للملف كله."""
    return create_app([])


@pytest.fixture
def window():
    """نافذة كاملة على جدول مبيعات فيه نص عربي وأعمدة مبالغ."""
    frame = pd.DataFrame(
        {
            "العميل": ["شركة النيل", "مصنع الدلتا", "مكتب الجيزة"],
            "المبلغ": [1000.0, 2500.0, 4000.0],
            "الكمية": [3, 5, 8],
        }
    )
    connection = duckdb.connect()
    connection.register("src", frame)
    win = main_window(DuckTableModel(connection, "src"), dataset_label="مبيعات", with_shell=True)
    yield win
    win.close()


def _choose(monkeypatch, template_index: int, target: Path) -> None:
    monkeypatch.setattr(
        controller, "ask_template", lambda _parent, _titles: PROFESSIONS[template_index].title_ar
    )
    monkeypatch.setattr(
        QFileDialog, "getSaveFileName", staticmethod(lambda *_a, **_k: (str(target), ""))
    )


#: محارف التحكم اللي بتعزل الاتجاه: LRI/RLI/FSI/PDI والعلامات الخفية.
_BIDI_CONTROLS = "\u2066\u2067\u2068\u2069\u200e\u200f\u202a\u202b\u202c\u202d\u202e"


def _plain(text: str) -> str:
    """النص من غير محارف عزل الاتجاه، عشان الرقم يتقارن زي ما القارئ شايفه."""
    return text.translate({ord(char): None for char in _BIDI_CONTROLS})


def test_the_button_sits_beside_the_excel_export(window) -> None:
    """الزرار في نفس مجموعة «الجدول» جنب تصدير الإكسل."""
    keys = list(window.shell.ribbon.buttons())
    assert "export" in keys
    assert "export_report" in keys
    assert keys.index("export_report") == keys.index("export") + 1


def test_exporting_writes_a_word_file_with_arabic_and_the_table_numbers(
    window, monkeypatch, tmp_path: Path
) -> None:
    """التصدير الفعلي: ملف وورد، عنوانه عربي، وفيه مجموع المبالغ 7,500."""
    target = tmp_path / "تقرير.docx"
    _choose(monkeypatch, 0, target)

    written = window.shell.export_report()

    assert written is not None
    assert written.exists()
    document = docx.Document(str(written))
    text = "\n".join(paragraph.text for paragraph in document.paragraphs)
    raw_cells = [cell.text for table in document.tables for row in table.rows for cell in row.cells]
    cells = [_plain(cell) for cell in raw_cells]
    assert PROFESSIONS[0].title_ar in text
    # «الجدول المقروء» وكلمة عربي تانية جوه الملف نفسه.
    assert "الجدول المقروء" in text
    assert "المبلغ · المجموع" in cells
    # صيغة الأرقام الجديدة: فاصلة آلاف (قرار محمد).
    assert "7,500.00" in cells
    assert "العميل" not in cells, "عمود نصي مش رقمي ما لوش مجموع"
    # والرقم معزول فعلاً: من غير العزل الـbidi بيقلب الرقم أو بيحرّك الأقواس.
    # من غير الشرط ده، حد يشيل العزل بعد شهر والاختبار مايقولش.
    total_cell = next(cell for cell in raw_cells if _plain(cell) == "7,500.00")
    assert "\u2066" in total_cell, repr(total_cell)
    assert "\u2069" in total_cell, repr(total_cell)


def test_html_is_written_when_the_name_ends_with_html(window, monkeypatch, tmp_path: Path) -> None:
    """نفس الزرار بيكتب HTML لو الاسم كده، والاتجاه RTL."""
    target = tmp_path / "تقرير.html"
    _choose(monkeypatch, 2, target)

    written = window.shell.export_report()

    assert written is not None
    assert written.suffix == ".html"
    text = written.read_text(encoding="utf-8")
    assert 'dir="rtl"' in text
    assert "7,500.00" in text


def test_the_source_workbook_lands_beside_the_report(window, monkeypatch, tmp_path: Path) -> None:
    """الملف اللي الأرقام بتشاور عليه بيتكتب جنب التقرير، ومش ناقص."""
    target = tmp_path / "تقرير.docx"
    _choose(monkeypatch, 0, target)

    written = window.shell.export_report()

    sources = list(tmp_path.glob("*-source.xlsx"))
    assert written is not None
    assert len(sources) == 1
    assert sources[0].stat().st_size > 0
