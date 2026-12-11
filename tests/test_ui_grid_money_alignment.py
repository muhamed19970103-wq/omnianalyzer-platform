"""عمود الفلوس: النقطة العشرية على خط واحد.

العيب المقاس: كل مبلغ كان بيبدأ من نفس البكسل الشمال وينتهي في مكان مختلف،
فـ«505,000.00» و«5,005.00» نقطتهم العشرية مش على خط واحد. المحاسب بيقارن
المقادير رأسيًا، فالعمود لازم يتقري بالعين من غير ما العين تتحرك لكل صف.
"""

from __future__ import annotations

import pytest
from PySide6.QtCore import QRect, Qt
from PySide6.QtWidgets import QApplication

from omni.ui.app import create_app
from omni.ui.components.data_table import Column, DataTable

COLUMNS = [
    Column("code", "#", kind="number", width=60),
    Column("name", "البند"),
    Column("debit", "المبلغ", kind="number", width=180),
]
ROWS = [
    {"code": 1, "name": "إيجار", "debit": 505000.00},
    {"code": 2, "name": "كهرباء", "debit": 5005.00},
]


@pytest.fixture(scope="module")
def app() -> QApplication:

    return create_app([])


def _ink_edges(pixmap, rect) -> tuple[int, int] | None:
    image = pixmap.toImage()
    xs = [
        x
        for x in range(rect.left(), rect.right() + 1)
        for y in range(rect.top(), rect.bottom() + 1)
        if image.pixelColor(x, y).red() < 140
    ]
    return (min(xs), max(xs)) if xs else None


def test_a_number_column_answers_right_alignment(app: QApplication) -> None:
    table = DataTable(COLUMNS, ROWS, "light")
    table.resize(600, 200)
    table.show()
    app.processEvents()
    model = table.model
    column = 2
    alignment = model.data(model.index(0, column), int(Qt.ItemDataRole.TextAlignmentRole))
    assert alignment & int(Qt.AlignmentFlag.AlignRight)
    table.close()


def test_the_decimal_points_sit_on_one_pixel(app: QApplication) -> None:
    table = DataTable(COLUMNS, ROWS, "light")
    table.resize(600, 200)
    table.show()
    app.processEvents()
    pixmap = table.view.viewport().grab()
    model = table.model
    column = 2

    edges = []
    for row in range(len(ROWS)):
        rect = table.view.visualRect(model.index(row, column))
        assert rect.isValid(), f"row {row} has no cell rect"
        edges.append(_ink_edges(pixmap, rect))
    table.close()

    assert all(edge is not None for edge in edges), edges
    # الحد اليمين واحد للرقمين، والذيل العشري هو نفسه «.00» في الاتنين،
    # فالنقطة العشرية بتقع على نفس البكسل. والحد الشمال مختلف: الطولين مختلفين.
    assert edges[0][1] == edges[1][1], edges
    assert edges[0][0] != edges[1][0], edges


def test_the_header_sits_over_its_numbers(app: QApplication) -> None:
    """عنوان العمود الرقمي على نفس الحد اليمين اللي الأرقام بتقف عنده."""
    table = DataTable(COLUMNS, ROWS, "light")
    table.resize(600, 220)
    table.show()
    app.processEvents()
    header = table.view.horizontalHeader()
    column = 2
    section = QRect(
        header.sectionViewportPosition(column), 0, header.sectionSize(column), header.height()
    )
    header_ink = _ink_edges(header.grab(), section)
    cell_rect = table.view.visualRect(table.model.index(0, column))
    cell_ink = _ink_edges(table.view.viewport().grab(), cell_rect)
    table.close()

    assert header_ink is not None
    assert cell_ink is not None
    # بيكسل واحد فرق بين حبر الحرف وحبر الرقم؛ العنوان والرقم على خط واحد.
    assert abs(header_ink[1] - cell_ink[1]) <= 1, (header_ink, cell_ink)


def test_a_number_column_takes_its_content_width_not_the_leftover(app: QApplication) -> None:
    """الفراغ بيروح للعمود النصي، مش لعمود الأرقام."""
    table = DataTable(COLUMNS, ROWS, "light")
    table.resize(900, 220)
    table.show()
    app.processEvents()
    header = table.view.horizontalHeader()
    number_width = header.sectionSize(2)
    text_width = header.sectionSize(1)
    table.close()

    assert number_width < 220, number_width
    assert text_width > number_width, (text_width, number_width)
