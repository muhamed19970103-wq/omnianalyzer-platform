"""صف الإجمالي بيجمع الكميات، ومش بيجمع المعرّفات.

العيب اللي الاختبارات دي بتحرسه: صف الإجمالي كان بيجمع كل عمود رقمي، فمجموع
أرقام القيود (1000 + 1001 + …) طلع 12,066 في خانة قارئها محاسب بيقراها مبلغ.
رقم القيد وكود الحساب والسنة أرقام، بس مش كميات.
"""

from __future__ import annotations

import os
from typing import Any

import duckdb
import pandas as pd
import pytest
from PySide6.QtCore import Qt

from omni.ui.app import create_app
from omni.ui.grid import DuckTableModel, TotalRow

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture(scope="module")
def app():

    return create_app([])


def _model(columns: dict[str, list[object]]) -> Any:

    connection = duckdb.connect()
    connection.register("src", pd.DataFrame(columns))
    return DuckTableModel(connection, "src")


@pytest.mark.usefixtures("app")
def test_a_document_number_is_not_added_up() -> None:
    """رقم القيد متسلسل: بيتشال من الإجمالي، والمبلغ بيفضل."""
    model = _model(
        {
            "رقم القيد": [1000, 1001, 1002],
            "المبلغ": [12500.0, 4300.5, 8800.0],
            "الحالة": ["مدفوع", "معلق", "مدفوع"],
        }
    )
    assert model.measure_columns() == ["المبلغ"]
    assert model.totals() == {"المبلغ": 25600.5}


@pytest.mark.usefixtures("app")
def test_an_account_code_is_not_added_up_even_when_its_values_are_not_in_a_run() -> None:
    """الاسم بيقول معرّف: كود الحساب بيتشال ولو قيمه مش متسلسلة."""
    model = _model({"كود الحساب": [1101, 1102, 2101], "المبلغ": [10.0, 20.0, 30.0]})
    assert model.measure_columns() == ["المبلغ"]


@pytest.mark.usefixtures("app")
def test_an_integer_amount_that_is_not_a_run_still_adds_up() -> None:
    """مبلغ صحيح مش متسلسل: بيتجمع. الحماية مش «كل عدد صحيح»."""
    model = _model({"المبلغ": [100, 200, 300]})
    assert model.measure_columns() == ["المبلغ"]
    assert model.totals() == {"المبلغ": 600}


@pytest.mark.usefixtures("app")
def test_the_total_row_leaves_the_identifier_columns_blank() -> None:
    """الخانة اللي تحت رقم القيد فاضية، والخانة اللي تحت المبلغ فيها المجموع."""
    model = _model({"رقم القيد": [1000, 1001], "المبلغ": [12500.0, 4300.5]})
    row = TotalRow(model)
    labels = {
        model.column_label(column): row.label(column).text()
        for column in range(model.columnCount())
    }
    assert labels["رقم القيد"].strip() == ""
    assert "16,800.50" in labels["المبلغ"]


@pytest.mark.usefixtures("app")
def test_a_cell_that_is_cut_on_screen_keeps_its_whole_text_in_the_tooltip() -> None:
    """«…» على الشاشة مسموح بس بشرط إن التلميح بيوري النص كامل."""
    long_text = "قيد توريد بمبلغ مؤجل السداد رقم 7"
    model = _model({"البيان": [long_text], "المبلغ": [10.0]})
    column = [model.column_label(i) for i in range(model.columnCount())].index("البيان")
    shown = model.data(model.index(0, column), Qt.ItemDataRole.ToolTipRole)
    assert shown == long_text
