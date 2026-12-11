"""عرض الأعمدة: العمود الأخير ما بياكلش المساحة، والسكرول الأفقي بيفضل شغال.

العيب اللي الاختبارات دي بتحرسه: `setStretchLastSection(True)` كان بيدي العمود
الأخير كل المساحة الفاضلة، فعمود «الحالة» اللي محتواه ست كلمات كان بياخد نص
الجدول وأعمدة الأسماء تتزنق في شريحة.
"""

from __future__ import annotations

import os
from typing import Any

import duckdb
import pandas as pd
import pytest

from omni.ui.app import create_app
from omni.ui.grid import DuckTableModel, VirtualGrid

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture(scope="module")
def app():

    return create_app([])


def _grid(app: object, columns: dict[str, list[object]], width: int) -> Any:

    connection = duckdb.connect()
    connection.register("src", pd.DataFrame(columns))
    grid = VirtualGrid(DuckTableModel(connection, "src"))
    grid.resize(width, 420)
    grid.show()
    app.processEvents()
    return grid


@pytest.mark.usefixtures("app")
def test_the_last_column_does_not_take_the_leftover_space(app) -> None:
    """عمود قصير في الآخر ما بياخدش أكتر من نصيبه من المساحة."""
    grid = _grid(
        app,
        {
            "#": [1, 2],
            "العميل": ["شركة النيل للتوريدات", "مؤسسة الدلتا"],
            "البند": ["توريد", "خدمات"],
            "المبلغ": [12500.0, 4300.5],
            "الحالة": ["مدفوع", "معلق"],
        },
        1200,
    )
    try:
        widths = [grid.columnWidth(index) for index in range(grid.model().columnCount())]
        assert widths[-1] < sum(widths) / 3, f"العمود الأخير واخد {widths[-1]} من {sum(widths)}"
        # والمساحة كلها مستغلة: الجدول مش سايب فراغ على الآخر.
        assert sum(widths) >= grid.viewport().width() - 2
    finally:
        grid.close()


@pytest.mark.usefixtures("app")
def test_a_wide_table_still_scrolls_sideways(app) -> None:
    """لما الأعمدة تبقى أوسع من الشاشة، السكرول الأفقي بيرجع."""
    columns: dict[str, list[object]] = {"#": [1, 2]}
    for index in range(8):
        columns[f"عمود طويل رقم {index}"] = [
            "قيمة طويلة جدا للاختبار رقم واحد",
            "قيمة أخرى طويلة رقم اثنين",
        ]
    grid = _grid(app, columns, 700)
    try:
        assert grid.horizontalScrollBar().maximum() > 0, "جدول أوسع من الشاشة ومش بيسكرول"
    finally:
        grid.close()
