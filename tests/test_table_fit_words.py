"""الخانة ما بتقصّش رقم: النص اللي مش داخل بيتقص من أوله وبعلامة ظاهرة.

العيب اللي الاختبار ده بيحرسه: الجدول كان بيرسم النص كامل والقص بيحصل عند حدّ
الخانة من غير أي علامة، فمبلغ 5,000.00 كان يظهر «00.00» — رقم غلط بثقة.
"""

from __future__ import annotations

import os

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from omni.ui.components.data_table import (
    MIN_TEXT_COLUMN_W,
    CellDelegate,
    Column,
    DataTable,
    fit_words,
)

NOTE = "القيد JV-2: المدين 0.00 والدائن 51,981.00."


@pytest.fixture(scope="module", autouse=True)
def app():
    """One application for the whole file."""
    return QApplication.instance() or QApplication([])


def _advance(text: str) -> float:
    """عرض تقريبي: كل حرف 10 وحدات."""
    return len(text) * 10.0


def test_text_that_fits_is_left_exactly_as_it_is() -> None:
    assert fit_words(NOTE, 10_000.0, _advance) == NOTE


def test_a_narrow_cell_keeps_the_meaning_and_marks_the_cut() -> None:
    """خانة ضيقة: بداية الجملة (المعنى) بتفضل، والقص معليه علامة."""
    fitted = fit_words(NOTE, 250.0, _advance)
    assert "…" in fitted, fitted
    assert fitted.startswith("القيد JV-2:"), fitted
    assert len(fitted.split()) > 2, fitted


def test_the_cut_never_lands_inside_a_word() -> None:
    """اللي بيفضل كلمات كاملة بترتيبها، مفيش كلمة متقطّعة."""
    fitted = fit_words(NOTE, 250.0, _advance)
    kept = [word for word in fitted.split() if word != "…"]
    original = NOTE.split()
    positions = [original.index(word) for word in kept]
    assert positions == list(range(positions[0], positions[0] + len(positions))), fitted


def test_a_number_is_never_shown_in_pieces() -> None:
    """مفيش جزء من رقم بيتطبع لوحده: «981.00» مش رقم."""
    for width in (60.0, 120.0, 200.0, 300.0, 420.0):
        fitted = fit_words(NOTE, width, _advance)
        assert "981.00" not in fitted.replace("51,981.00", ""), (width, fitted)


def test_the_table_paints_whole_words_of_the_sentence() -> None:
    """الشبكة نفسها: النص اللي بيترسم كلمات كاملة من بداية الجملة، مش رشّة أرقام."""
    table = DataTable([Column("note", "الملاحظة", kind="text", align="start")])
    table.resize(400, 200)
    table.set_rows([{"note": NOTE}])
    index = table.model.index(0, 0)
    painted = table.delegate.shown_text(index, 90.0)
    assert painted.startswith("القيد"), painted
    assert "…" in painted, painted
    assert all(word in NOTE.split() or word == "…" for word in painted.split()), painted


def test_a_prose_column_keeps_a_minimum_width() -> None:
    """عمود النص الطويل بيفضل له حد أدنى، والجدول بيتحرك أفقيًا بدل ما يسحقه."""
    table = DataTable(
        [
            Column("index", "", kind="index", width=40),
            Column("note", "الملاحظة", kind="text", align="start", prose=True),
            Column("ref", "المرجع", kind="text", align="start", width=120),
        ]
    )
    table.resize(420, 200)
    table.set_rows([{"index": 1, "note": NOTE, "ref": "مدين · JV-1"}])
    table.show()
    QApplication.instance().processEvents()
    assert table.view.columnWidth(1) >= MIN_TEXT_COLUMN_W, table.view.columnWidth(1)


def test_six_text_columns_stay_on_screen_without_scrolling() -> None:
    """الأرقام أهم من نص كامل: ستة أعمدة عادية بتتوزّع عدل بلا تمرير أفقي."""
    table = DataTable(
        [Column(f"c{index}", f"عمود {index}", kind="text", align="start") for index in range(6)]
    )
    table.resize(845, 200)
    table.set_rows([{f"c{index}": "قيمة" for index in range(6)}])
    table.show()
    QApplication.instance().processEvents()
    assert table.view.horizontalScrollBar().maximum() == 0, "الجدول بقى بيتحرك أفقيًا"
    for index in range(6):
        assert table.view.columnWidth(index) > 0, index


def test_measuring_without_a_parent_widget_does_not_crash() -> None:
    """أول رسم ممكن يحصل قبل ما يكون للعنصر أب: بنقيس بخط التطبيق بدل ما نرمي."""
    table = DataTable([Column("note", "الملاحظة", kind="text", align="start")])
    table.set_rows([{"note": NOTE}])
    index = table.model.index(0, 0)
    lone = CellDelegate(table.model, "light")
    shown = lone.shown_text(index, 90.0)
    assert shown.startswith("القيد"), shown
