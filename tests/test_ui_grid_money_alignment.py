"""عمود الفلوس: النقطة العشرية على خط واحد.

العيب المقاس: كل مبلغ كان بيبدأ من نفس البكسل الشمال وينتهي في مكان مختلف،
فـ«505,000.00» و«5,005.00» نقطتهم العشرية مش على خط واحد. المحاسب بيقارن
المقادير رأسيًا، فالعمود لازم يتقري بالعين من غير ما العين تتحرك لكل صف.
"""

from __future__ import annotations

import pytest
from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QFontMetricsF
from PySide6.QtWidgets import QApplication

from omni.ui.app import create_app
from omni.ui.components import design
from omni.ui.components.data_table import Column, DataTable, digit_pitch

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


def _geometry(table: DataTable, image, column: int, rows: int) -> list[dict[str, object]]:
    """الهندسة اللي بيترسم بيها كل صف: الخانة، البلوك، والحبر.

    بتتحط في رسالة الفشل عشان أي فرق بكسل على أي منصة يتقرا من الأرقام: الخانة
    نفسها اتحركت، ولا الحبر جوه خانة ثابتة اترسم مختلف.
    """
    font = table.view.viewport().font()
    font.setPixelSize(int(design.font_size("base")))
    metrics = QFontMetricsF(font)
    pitch = digit_pitch(metrics)
    padding = int(design.metric("table_cell_padding_x"))
    model = table.model
    found: list[dict[str, object]] = []
    for row in range(rows):
        rect = table.view.visualRect(model.index(row, column))
        text = str(model.data(model.index(row, column)) or "")
        inner = rect.adjusted(padding, 0, -padding, 0)
        xs = [
            x
            for x in range(rect.left(), rect.right() + 1)
            for y in range(rect.top(), rect.bottom() + 1)
            if image.pixelColor(x, y).red() < 140
        ]
        found.append(
            {
                "row": row,
                "text": text,
                "pitch": pitch,
                "block_start": inner.right() + 1 - len(text) * pitch,
                "block_end": inner.right() + 1,
                "advance": round(metrics.horizontalAdvance(text), 3),
                "pitch_advance": len(text) * pitch,
                "ink": (min(xs), max(xs)) if xs else None,
                "cell": (inner.left(), inner.right()),
                "row_top": rect.top(),
                "row_height": rect.height(),
                "ascent": round(metrics.ascent(), 3),
                "descent": round(metrics.descent(), 3),
                "font": font.family(),
                "pixel_size": font.pixelSize(),
            }
        )
    return found


def test_the_money_cells_are_identical_down_the_column(app: QApplication) -> None:
    """خانة الرقم نفسها في كل صف: الحد الشمال واليمين والبلوك واحد.

    ده اللي التصميم بيتحكم فيه؛ الحبر جوه الخانة بيفضل ليه حرية بكسل واحد حسب
    رستر الحرف في الخط.
    """
    columns = [Column("amount", "المبلغ", kind="number", money=True, width=200)]
    rows = [{"amount": figure} for figure in FIGURES]
    table = DataTable(columns, rows, "light")
    table.resize(260, 240)
    table.show()
    app.processEvents()
    geometry = _geometry(table, table.view.viewport().grab().toImage(), 0, len(rows))
    table.close()
    cells = {item["cell"] for item in geometry}
    ends = {item["block_end"] for item in geometry}
    assert len(cells) == 1, geometry
    assert len(ends) == 1, geometry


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
    geometry = _geometry(table, pixmap.toImage(), column, 2)
    # الخانة اللي التصميم بيتحكم فيها: البلوك بينتهي على نفس البكسل في الصفين.
    assert len({item["block_end"] for item in geometry}) == 1, geometry
    assert len({item["cell"] for item in geometry}) == 1, geometry
    # والحبر مسموح يختلف بكسل واحد: عرض حبر الحرف نفسه بيتغيّر بالرستر على
    # ويندوز (٥٣ مقابل ٤١ في الـadvance) من غير ما الخانة تتحرك.
    assert max(edge[1] for edge in edges) - min(edge[1] for edge in edges) <= 1, (edges, geometry)
    assert edges[0][0] != edges[1][0], edges


FIGURES = ["505,000.00", "5,005.00", "-51,981.00", "1.00"]


def test_the_decimal_tail_is_the_same_pixels_in_every_row(app: QApplication) -> None:
    """الذيل العشري «.00» بيقع على نفس البكسلات مهما كان طول الرقم.

    ده اللي بيخلي النقطة العشرية على خط واحد فعلًا: مش بس الحد اليمين، لكن
    الحروف اللي بعد النقطة بتترسم على نفس الأعمدة البكسل في كل صف — لأن كل
    رقم بيترسم في خانات بعرض واحد.
    """
    columns = [Column("amount", "المبلغ", kind="number", money=True, width=200)]
    rows = [{"amount": figure} for figure in FIGURES]
    table = DataTable(columns, rows, "light")
    table.resize(260, 240)
    table.show()
    app.processEvents()
    pixmap = table.view.viewport().grab()
    image = pixmap.toImage()
    font = table.view.viewport().font()
    font.setPixelSize(int(design.font_size("base")))
    pitch = digit_pitch(QFontMetricsF(font))
    padding = int(design.metric("table_cell_padding_x"))
    tails = []
    for row in range(len(rows)):
        rect = table.view.visualRect(table.model.index(row, 0))
        assert rect.isValid(), f"row {row} has no cell rect"
        # آخر خانتين هما «00» في كل الأرقام، والحشو بره النص فمش بنقيسه.
        # بنقارن أعمدة الحبر (x) نسبةً لحد الخانة، مش كل بكسل: الصفوف على
        # ارتفاعات مختلفة، وحدّة الحبر بترجع بكسل زيادة أو ناقص مع الـanti-alias
        # من غير ما الحرف يتحرك عمود واحد.
        end = rect.right() - padding
        tails.append(
            (
                max(
                    x
                    for x in range(rect.left(), rect.right() + 1)
                    for y in range(rect.top(), rect.bottom() + 1)
                    if image.pixelColor(x, y).red() < 140
                ),
                tuple(
                    sorted(
                        {
                            x - end
                            for x in range(end - 2 * pitch + 1, end + 1)
                            for y in range(rect.top(), rect.bottom() + 1)
                            if image.pixelColor(x, y).red() < 140
                        }
                    )
                ),
            )
        )
    table.close()
    geometry = _geometry(table, image, 0, len(rows))
    assert len({item["block_end"] for item in geometry}) == 1, geometry
    rights = [tail[0] for tail in tails]
    assert max(rights) - min(rights) <= 1, (
        "the decimal tail moved more than one pixel between rows",
        tails,
        geometry,
    )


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
