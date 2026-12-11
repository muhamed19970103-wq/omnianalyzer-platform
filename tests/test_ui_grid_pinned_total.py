"""Pinned columns and the total row: the reader keeps their place and the sum.

The design (SCREENS-B, «البيانات / الجدول») asks for a row number and the account
code pinned with a shade, and a fixed total row under the rows. Both are checked
here against the database itself, not against a second copy of the number.
"""

from __future__ import annotations

import os

import duckdb
import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QWheelEvent
from PySide6.QtWidgets import QApplication

from omni.ui import b_theme
from omni.ui.app import create_app
from omni.ui.grid import DuckTableModel, VirtualGrid


@pytest.fixture(scope="module")
def app():
    """One application for the whole module."""
    return create_app([])


@pytest.fixture
def view(app):
    """A wide table, so the columns really do scroll under the pinned block."""
    connection = duckdb.connect()
    connection.execute(
        """
        CREATE TABLE src AS SELECT
            range AS code,
            'حساب المصروفات العمومية رقم ' || range AS name,
            range * 10.5 AS amount,
            CASE WHEN range % 2 = 0 THEN 'القاهرة' ELSE 'الجيزة' END AS city,
            'ملاحظة على القيد المحاسبي رقم ' || range AS note,
            range * 2 AS debit,
            'مستند ' || range AS document,
            '2026-01-' || lpad(CAST(range AS VARCHAR), 2, '0') AS day
        FROM range(1, 41)
        """
    )
    b_theme.apply(app, "light")
    grid = VirtualGrid(DuckTableModel(connection, "src"))
    grid.resize(900, 480)
    grid.show()
    app.processEvents()
    yield grid
    grid.close()


def column_of(view: VirtualGrid, label: str) -> int:
    """The model column that carries one column name."""
    model = view.model()
    return [model.column_label(i) for i in range(model.columnCount())].index(label)


def pixel(widget, x: int, y: int) -> str:
    """The colour one pixel of a widget is painted, as #RRGGBB."""
    return widget.grab().toImage().pixelColor(int(x), int(y)).name().upper()


def test_the_pinned_block_is_the_same_model_and_the_same_choice(view: VirtualGrid) -> None:
    """Nothing is copied: one model, one selection, so a click acts on both."""
    assert view.pinned.model() is view.model()
    assert view.pinned.selectionModel() is view.selectionModel()
    shown = [c for c in range(view.model().columnCount()) if not view.pinned.isColumnHidden(c)]
    assert shown == list(range(view.pinned_count)) == [0, 1]
    assert view.model().column_label(0) == "#"
    assert view.pinned.horizontalHeader().sectionSize(0) == view.horizontalHeader().sectionSize(0)


def test_the_pinned_block_sits_on_the_reading_edge(view: VirtualGrid) -> None:
    """In a right-to-left table the reading edge is the right side."""
    viewport = view.viewport().geometry()
    pinned = view.pinned.geometry()
    assert pinned.right() == viewport.right()
    assert pinned.top() == view.frameWidth()
    assert pinned.width() == view.columnWidth(0) + view.columnWidth(1)


def test_the_columns_scroll_under_the_pinned_block(view: VirtualGrid) -> None:
    """The rest of the table moves; the row number and the first column stay."""
    bar = view.horizontalScrollBar()
    assert bar.maximum() > 0, "the fixture must be wider than the view, or nothing scrolls"
    bar.setValue(bar.maximum())
    QApplication.instance().processEvents()
    assert view.pinned.geometry().right() == view.viewport().geometry().right()
    assert view.pinned.columnWidth(0) == view.columnWidth(0)
    assert not view.pinned.isColumnHidden(0)


def test_the_pinned_block_scrolls_with_the_rows(view: VirtualGrid) -> None:
    """One vertical position for both, so the pinned cells line up with their row."""
    bar = view.verticalScrollBar()
    bar.setValue(bar.maximum())
    QApplication.instance().processEvents()
    assert view.pinned.verticalScrollBar().value() == bar.value()


def test_the_wheel_over_the_pinned_block_scrolls_the_table(view: VirtualGrid) -> None:
    """A reader who scrolls over the pinned columns still moves the table."""
    bar = view.verticalScrollBar()
    bar.setValue(0)
    event = QWheelEvent(
        QPointF(10, 10),
        QPointF(10, 10),
        QPoint(0, 0),
        QPoint(0, -120),
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
        Qt.ScrollPhase.NoScrollPhase,
        False,
    )
    QApplication.sendEvent(view.pinned.viewport(), event)
    assert bar.value() > 0


def test_the_total_row_adds_up_the_numeric_columns(view: VirtualGrid) -> None:
    """The number in the total row is the database's own sum, to the piastre."""
    model = view.model()
    expected = model._connection.execute("SELECT sum(amount), sum(debit) FROM src").fetchone()
    assert view.total_row.label(0).text() == "الإجمالي"
    assert f"{expected[0]:,.2f}" in view.total_row.label(column_of(view, "amount")).text()
    assert f"{expected[1]:,.2f}" in view.total_row.label(column_of(view, "debit")).text()
    # A text column has nothing to add up, and says so by staying empty.
    assert view.total_row.label(column_of(view, "name")).text() == ""


def test_the_total_row_follows_the_filter(view: VirtualGrid) -> None:
    """Narrow the table and the total narrows with it."""
    whole = view.model().totals()["amount"]
    view.apply_filter("city", "القاهرة")
    QApplication.instance().processEvents()
    filtered = view.model().totals()["amount"]
    expected = (
        view.model()
        ._connection.execute("SELECT sum(amount) FROM src WHERE city = 'القاهرة'")
        .fetchone()[0]
    )
    assert filtered == pytest.approx(expected)
    assert filtered < whole
    assert f"{filtered:,.2f}" in view.total_row.label(column_of(view, "amount")).text()


def test_the_total_row_sits_under_the_rows(view: VirtualGrid) -> None:
    """It is part of the frame, not a row that scrolls away."""
    metrics = b_theme.tokens()["metrics"]["table"]
    total = view.total_row.geometry()
    viewport = view.viewport().geometry()
    assert total.height() == metrics["total_row_height"] == 26
    assert total.top() == viewport.bottom() + 1
    assert (total.x(), total.width()) == (viewport.x(), viewport.width())


def test_a_filter_field_names_its_column_without_cut_text(view: VirtualGrid) -> None:
    """The field carries no repeated word, and its tooltip names the column it narrows."""
    model = view.model()
    fields = view.filter_row.fields()
    assert fields, "the fixture has data columns to filter"
    for column, field in fields.items():
        assert field.placeholderText() == ""
        assert "…" not in field.placeholderText(), "an ellipsis reads as text that was cut"
        assert model.column_label(column) in field.toolTip()


def test_the_pinned_block_and_the_total_row_take_the_design_colours(app) -> None:
    """Both are painted from the token file, in each mode."""
    connection = duckdb.connect()
    connection.execute(
        "CREATE TABLE src AS SELECT range AS id, range * 2 AS amount FROM range(1, 9)"
    )
    grid = VirtualGrid(DuckTableModel(connection, "src"))
    grid.resize(700, 420)
    grid.show()
    try:
        for mode in ("light", "dark"):
            b_theme.apply(app, mode)
            app.processEvents()
            tokens = b_theme.tokens()["color"][mode]
            pinned = grid.pinned.geometry()
            inside_row = (
                pinned.top() + grid.horizontalHeader().height() + grid.filter_row.height() + 13
            )
            assert pixel(grid, pinned.left() + 4, inside_row) == tokens["bg_pinned"].upper()
            total = grid.total_row.geometry()
            assert pixel(grid, total.left() + 4, total.top() + total.height() - 4) == (
                tokens["bg_total_row"].upper()
            )
    finally:
        grid.close()


def test_no_filter_field_hangs_over_the_first_data_row(view: VirtualGrid) -> None:
    """كل حقل جوه صف الفلترة: مفيش حقل بنصه نازل على أول صف بيانات.

    الحقل كان بيطلع 26px جوه صف 24px، والقاعدة العامة بتاعة QLineEdit
    (padding 4px + min-height 18px) هي اللي كانت بترفعه، فأول صف في الجدول
    كان بيتقص من فوق — أول حاجة المراجع بيقراها.
    """
    row_height = view.filter_row.height()
    assert row_height > 0
    for column, field in view.filter_row.fields().items():
        assert field.geometry().bottom() < row_height, (
            column,
            field.geometry().getRect(),
            row_height,
        )
    # والمساحة المحجوزة فوق الصفوف بتساوي صف الفلترة: الرأس ويدجت بره الـviewport،
    # وصف الفلترة هو اللي بيتحجز له فوق الصفوف.
    assert view.extra_top == row_height, (view.extra_top, row_height)


def test_the_row_number_column_does_not_take_the_leftover_width(app) -> None:
    """عمود الترقيم بيفضل بعرضه المحسوب: الفاضي بيروح لأعمدة المحتوى.

    التوزيع بنسبة المحتوى كان بيدي عمود «#» نفس مساحة عمود نص، وترقيم بعرض
    193px مش مساحة مستحقّة.
    """
    connection = duckdb.connect()
    connection.execute(
        "CREATE TABLE src AS SELECT range AS id, 'حساب ' || range AS name, "
        "range * 10.5 AS amount FROM range(1, 41)"
    )
    b_theme.apply(app, "light")
    grid = VirtualGrid(DuckTableModel(connection, "src"))
    grid.resize(900, 480)
    grid.show()
    app.processEvents()
    try:
        widths = [grid.columnWidth(column) for column in range(grid.model().columnCount())]
        number_column = 0
        assert grid.model().is_row_number(number_column)
        text_column = 1
        assert widths[number_column] < widths[text_column], widths
        # والمجموع لسه بيغطي عرض الشاشة: الفاضي ما راحش هدر.
        assert sum(widths) >= grid.viewport().width() - 2, (widths, grid.viewport().width())
    finally:
        grid.close()


def _ink_right(image, x: int, y: int, width: int, height: int) -> int | None:
    """آخر بكسل فيه حبر في صف الخلية، أو None لو الخلية فاضية."""
    columns = [
        px
        for px in range(x, x + width)
        if any(image.pixelColor(px, py).lightness() < 120 for py in range(y, y + height))
    ]
    return columns[-1] if columns else None


def test_a_number_column_ends_on_one_pixel_down_the_whole_column(view: VirtualGrid) -> None:
    """كل رقم في العمود بينتهي على نفس البكسل: النقطة العشرية على خط واحد.

    من غير `AlignAbsolute` كانت Qt بتقرا AlignRight كحد البداية، وفي RTL
    البداية على اليمين — فالأرقام كانت بتتحاذى شمال الخلية، والعمود بيتقري
    كأن كل رقم في مكان. الاختبار بيقيس الحبر في الصورة مش الأعلام بس.
    """
    model = view.model()
    image = view.viewport().grab().toImage()
    numbers = [column for column in range(model.columnCount()) if model.is_number_column(column)]
    assert numbers, "the fixture has numeric columns"
    for column in numbers:
        edges = []
        tails = set()
        for row in range(min(6, model.rowCount())):
            rect = view.visualRect(model.index(row, column))
            edge = _ink_right(image, rect.x(), rect.y(), rect.width(), rect.height())
            assert edge is not None, (column, row, "the cell drew nothing")
            edges.append(edge)
            text = str(model.data(model.index(row, column)) or "")
            tails.add(text[-1:])
        if len(tails) == 1:
            # عمود كل صفوفه بتنتهي بنفس الحرف (المبالغ، «.00»): حد الحبر واحد.
            assert len(set(edges)) == 1, (column, sorted(edges))
        else:
            # عمود الكود: كل صف بينتهي بحرف مختلف، وعرض حبر الحرف نفسه بيختلف
            # بحد الحرف (side bearing) — فحد الحبر مش حد العمود. اللي التصميم
            # بيتحكم فيه هو حد الخانة، وده مسموح يختلف فيه الحبر بكسل واحد.
            assert max(edges) - min(edges) <= 1, (column, sorted(edges))


def test_the_total_lands_on_the_same_axis_as_the_column_above_it(view: VirtualGrid) -> None:
    """الإجمالي تحت أرقامه بالبكسل، مش في نص الخلية."""
    model = view.model()
    image = view.grab().toImage()
    total = view.total_row
    for column in range(model.columnCount()):
        if not model.is_number_column(column):
            continue
        label = total.label(column)
        if not label.text().strip():
            # A code is not summed, so that column carries no total to line up.
            continue
        origin = label.mapTo(view, label.rect().topLeft())
        total_edge = _ink_right(image, origin.x(), origin.y(), label.width(), label.height())
        rect = view.visualRect(model.index(0, column))
        corner = view.viewport().mapTo(view, rect.topLeft())
        cell_edge = _ink_right(image, corner.x(), corner.y(), rect.width(), rect.height())
        assert total_edge is not None, column
        assert cell_edge is not None, column
        assert abs(total_edge - cell_edge) <= 1, (column, total_edge, cell_edge)


def test_a_number_cell_asks_for_the_physical_right_edge() -> None:
    """`AlignAbsolute` موجودة: من غيرها AlignRight في RTL معناها حد البداية."""
    connection = duckdb.connect()
    connection.execute(
        "CREATE TABLE src AS SELECT range AS id, range * 2.5 AS amount FROM range(1, 9)"
    )
    model = DuckTableModel(connection, "src")
    flags = model.number_alignment(1)
    assert flags is not None
    assert int(flags) & int(Qt.AlignmentFlag.AlignAbsolute)
    assert int(flags) & int(Qt.AlignmentFlag.AlignRight)
