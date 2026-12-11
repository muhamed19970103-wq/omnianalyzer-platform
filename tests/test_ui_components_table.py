"""The data grid: pages, ordering, the pinned total, and the states in its cells."""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import (
    QRect,
    Qt,
)
from PySide6.QtGui import QImage, QPainter
from PySide6.QtWidgets import QApplication

from omni.ui.components import (
    Column,
    DataTable,
    design,
)
from omni.ui.components.data_table import STATUS_ROLE, TableModel, draw_at_pitch
from omni.ui.components.numbers import DASH

COLUMNS = (
    Column("code", "الكود", 74),
    Column("name", "اسم الحساب", 200, "text", "start"),
    Column("debit", "مدين", 104, "number", "end"),
    Column("state", "الحالة", 56, "status", "center"),
)


@pytest.fixture(scope="module", autouse=True)
def app():
    """One application for the module, offscreen and right to left."""
    existing = QApplication.instance()
    application = existing if isinstance(existing, QApplication) else QApplication([])
    application.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
    return application


def _rows(count: int) -> list[dict[str, object]]:
    return [
        {
            "code": 1000 + index,
            "name": f"حساب {index}",
            "debit": float(index) * 10,
            "state": "ok" if index % 2 else "diff",
        }
        for index in range(1, count + 1)
    ]


def test_an_unknown_column_kind_is_refused() -> None:
    with pytest.raises(ValueError, match="unknown kind"):
        Column("x", "س", 10, "sparkle")
    with pytest.raises(ValueError, match="unknown align"):
        Column("x", "س", 10, "text", "diagonal")


def test_every_height_comes_from_the_design() -> None:
    table = DataTable(COLUMNS, _rows(3), "light")
    assert table.view.verticalHeader().defaultSectionSize() == design.metric("table_row_h")
    assert table.view.rowHeight(0) == design.metric("table_row_h")
    assert table.view.horizontalHeader().height() == design.metric("table_header_h")
    assert table.total.height() == design.metric("table_total_row_h")
    assert table.footer.height() == design.metric("table_footer_h")


def test_the_footer_says_which_rows_are_on_screen_in_latin_digits() -> None:
    table = DataTable(COLUMNS, _rows(148), "light", page_size=18)
    assert table.page_count == 9
    assert table.range_text == "عرض 1 إلى 18 من 148 صفًا"
    table.set_page(2)
    assert table.range_text == "عرض 19 إلى 36 من 148 صفًا"
    assert len(table.rows) == 18


def test_turning_a_page_says_so() -> None:
    table = DataTable(COLUMNS, _rows(60), "light", page_size=25)
    seen: list[int] = []
    table.pageChanged.connect(seen.append)
    table.set_page(3)
    assert seen == [3]
    assert table.page == 3
    table.set_page(99)
    assert table.page == 3


def test_a_new_page_size_starts_again_from_the_first_page() -> None:
    table = DataTable(COLUMNS, _rows(60), "light", page_size=25)
    table.set_page(2)
    table.set_page_size(50)
    assert table.page == 1
    assert table.page_count == 2
    assert table.range_text == "عرض 1 إلى 50 من 60 صفًا"


def test_the_footer_buttons_move_between_pages() -> None:
    table = DataTable(COLUMNS, _rows(60), "light", page_size=25)
    table.footer.next.click()
    assert table.page == 2
    table.footer.previous.click()
    assert table.page == 1


def test_ordering_is_numeric_not_alphabetical() -> None:
    rows = [
        {"code": 1, "name": "ب", "debit": 90.0, "state": "ok"},
        {"code": 2, "name": "أ", "debit": 100.0, "state": "ok"},
        {"code": 3, "name": "ج", "debit": 9.0, "state": "ok"},
    ]
    table = DataTable(COLUMNS, rows, "light")
    seen: list[tuple[str, str]] = []
    table.sortChanged.connect(lambda key, order: seen.append((key, order)))
    table.sort_by(2)
    assert [row[2] for row in table.rows] == [9.0, 90.0, 100.0]
    assert seen == [("debit", "asc")]
    table.sort_by(2)
    assert [row[2] for row in table.rows] == [100.0, 90.0, 9.0]
    assert seen[-1] == ("debit", "desc")


def test_ordering_keeps_the_pages_aligned() -> None:
    table = DataTable(COLUMNS, _rows(30), "light", page_size=10)
    table.sort_by(2)
    assert table.range_text == "عرض 1 إلى 10 من 30 صفًا"
    assert table.rows[0][2] == 10.0


def test_a_status_cell_answers_with_its_state_and_no_words() -> None:
    model = TableModel(COLUMNS)
    model.set_rows([{"code": 1, "name": "س", "debit": 1.0, "state": "tagged"}])
    index = model.index(0, 3)
    assert model.data(index, STATUS_ROLE) == "tagged"
    assert model.data(index, int(Qt.ItemDataRole.DisplayRole)) == ""
    number = model.index(0, 2)
    # نظام الأرقام واحد للبرنامج كله (`omni.format.numbers.NUMERALS`) = لاتيني.
    assert model.data(number, int(Qt.ItemDataRole.DisplayRole)) == "1.00"
    assert model.data(model.index(0, 0), int(Qt.ItemDataRole.DisplayRole)) == "1"


def test_a_missing_number_is_a_dash_and_a_missing_word_is_empty() -> None:
    model = TableModel(COLUMNS)
    model.set_rows([{"code": None, "name": None, "debit": None, "state": "ok"}])
    assert model.data(model.index(0, 2)) == DASH
    assert model.data(model.index(0, 1)) == ""


def test_the_total_row_carries_one_word_per_column() -> None:
    table = DataTable(COLUMNS, _rows(3), "light")
    table.set_total({"debit": -11479303.75})
    words = table.total.words
    assert words[0] == ""
    # القاعدة العامة: السالب `-11,479,303.75` مش `(11,479,303.75)`. التوقع القديم
    # كان بيقيس الافتراضي القديم لوحدة الصيغة، والقوس بقى اختيار صريح.
    assert words[3] == "\u200e-11,479,303.75"
    assert words[2] == "الإجمالي"
    assert table.total_row_visible is True


def test_the_total_row_follows_the_columns() -> None:
    table = DataTable(COLUMNS, _rows(3), "light")
    table.set_total({"debit": 10.0})
    table.resize(910, 400)
    table.show()
    positions, widths = table.total.cell_geometry()
    header = table.view.horizontalHeader()
    assert len(positions) == len(COLUMNS) + 1
    assert widths[1] == header.sectionSize(0)
    assert positions[1] == header.sectionViewportPosition(0)


def test_taking_the_total_away_hides_the_row() -> None:
    table = DataTable(COLUMNS, _rows(3), "light")
    table.set_total({"debit": 1.0})
    table.set_total(None)
    assert table.total_row_visible is False
    assert table.total.words == []


def test_an_empty_table_says_it_is_empty() -> None:
    table = DataTable(COLUMNS, [], "light")
    assert table.empty_visible is True
    assert table.view.isVisibleTo(table) is False
    # «عرض 0 إلى 0 من 0» تحت جدول فاضي بتتقري عطل عدّاد؛ الفوتر بقى يقول
    # «لا صفوف لعرضها» بدلها.
    assert table.range_text == "لا صفوف لعرضها"


def test_choosing_a_row_says_which_one() -> None:
    table = DataTable(COLUMNS, _rows(5), "light")
    seen: list[int] = []
    table.rowActivated.connect(seen.append)
    table.view.setCurrentIndex(table.model.index(2, 0))
    assert seen == [2]


def test_the_grid_repaints_in_the_other_mode() -> None:
    table = DataTable(COLUMNS, _rows(3), "light")
    table.set_theme("dark")
    assert table.mode == "dark"
    assert table.delegate.mode == "dark"
    assert design.colour("table_header_bg", "dark") in table.view.horizontalHeader().styleSheet()


def test_a_money_figure_is_drawn_as_one_run_not_a_cell_per_character() -> None:
    """«107,897.21» بتترسم مرة واحدة: مفيش خانة لكل حرف تفكّك الرقم.

    الرسم بخانة لكل حرف (بعرض أوسع رقم) كان بيطلّع «107 . 897 . 21» في ٧ شاشات،
    لأن الخط مش tabular والخانة أوسع من الحرف. التست بيمسك الرسم نفسه: نداء
    `drawText` واحد للنص كله.
    """
    image = QImage(200, 30, QImage.Format.Format_ARGB32)
    image.fill(0)
    painter = QPainter(image)
    try:
        calls: list[str] = []
        original = painter.drawText

        def record(rect: QRect, align: int, text: str) -> None:  # type: ignore[override]
            calls.append(text)
            original(rect, align, text)

        painter.drawText = record  # type: ignore[method-assign]
        draw_at_pitch(painter, QRect(0, 0, 200, 30), 0x0002, "107,897.21", 7)
    finally:
        painter.end()

    assert calls == ["107,897.21"], calls
