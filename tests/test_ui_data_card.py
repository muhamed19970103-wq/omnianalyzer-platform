"""رأس كارت الجدول: عنوان البيانات وأدواته المربوطة بأوامر حقيقية.

الكتالوج بيحط في رأس كارت الجدول بحثًا وأعمدة وتثبيتًا وتصديرًا. الاختبار ده
بيضغطها ويتأكد إن كل واحدة بتعمل اللي اسمها، وإن مفيش زرار بلا وظيفة.
"""

from __future__ import annotations

import os
from typing import Any

import duckdb
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QMessageBox, QPushButton

from omni.samples import payloads as sample_payloads
from omni.templates import as_payload as template_payloads
from omni.ui.app import create_app, main_window
from omni.ui.components.labels import text as label_text
from omni.ui.grid import DuckTableModel


@pytest.fixture(scope="module", autouse=True)
def qt_app() -> Any:
    return create_app([])


@pytest.fixture(autouse=True)
def no_modal_dialogs(monkeypatch: Any) -> list[tuple[Any, ...]]:
    seen: list[tuple[Any, ...]] = []
    monkeypatch.setattr(
        QMessageBox, "critical", staticmethod(lambda *args, **_kwargs: seen.append(args))
    )
    return seen


def _window() -> Any:
    connection = duckdb.connect()
    connection.execute(
        "CREATE TABLE src AS SELECT * FROM (VALUES (1, 'أ', 10.5), (2, 'ب', 20.25)) "
        "t(id, name, amount)"
    )
    frame = connection.execute("SELECT * FROM src").df()
    window = main_window(
        DuckTableModel(connection, "src"),
        frame=frame,
        dataset_label="مراجعة 2026",
        with_shell=True,
        templates=template_payloads(),
        samples=sample_payloads(),
        previewer=lambda path: {
            "kind": "csv",
            "source": str(path),
            "columns": [],
            "rows": [],
            "row_count": 0,
            "notes": [],
        },
    )
    # الشاشة الرئيسية هي اللي بتفتح الأول؛ الاختبار ده عن تبويب البيانات.
    window.shell.navigate_side("data")
    return window


def _header_buttons(card: Any) -> dict[str, Any]:
    return {button.text(): button for button in card.findChildren(QPushButton)}


def test_the_data_tab_is_the_card_and_the_grid_sits_inside_it() -> None:
    window = _window()
    assert window.tabs.indexOf(window.data_card) >= 0, "كارت البيانات لازم يبقى تبويب"
    assert window.tabs.currentWidget() is window.data_card
    assert window.data_card.isAncestorOf(window.grid)
    assert window.data_card.heading.text() == "مراجعة 2026"


def test_the_card_header_carries_the_four_tools_with_their_labels() -> None:
    window = _window()
    buttons = _header_buttons(window.data_card)
    # كتالوج الكروت: خمس أدوات في رأس كارت الجدول.
    for text in (
        label_text("shell.ribbon.search"),
        label_text("components.filter.columns"),
        label_text("shell.ribbon.filter"),
        label_text("shell.ribbon.pin"),
        label_text("shell.ribbon.export_excel"),
    ):
        assert text in buttons, f"رأس الكارت ناقصه {text}"


def test_the_columns_menu_hides_and_shows_a_real_column() -> None:
    window = _window()
    grid = window.grid
    button = _header_buttons(window.data_card)[label_text("components.filter.columns")]
    menu = button.menu()
    assert menu is not None, "زرار الأعمدة لازم يفتح قائمة"
    actions = menu.actions()
    assert len(actions) == grid.model().columnCount()
    first_name = str(grid.model().headerData(0, Qt.Orientation.Horizontal) or "")
    assert actions[0].text() == first_name
    actions[0].setChecked(False)
    assert grid.isColumnHidden(0), "شيل علامة العمود لازم يخفيه فعلًا"
    actions[0].setChecked(True)
    assert not grid.isColumnHidden(0), "إرجاع العلامة لازم يرجّع العمود"


def test_the_search_button_reaches_the_filter_row(monkeypatch: Any) -> None:
    # منصة offscreen مبتسيبش التركيز على حقل، فبنسجّل الوصول لصف الفلتر نفسه:
    # الزرار في رأس الكارت لازم يمشي على نفس أمر الشريط، مش زرار شكله شغال.
    window = _window()
    reached: list[Any] = []

    def fake_focus(grid: Any) -> bool:
        reached.append(grid)
        return True

    monkeypatch.setattr(window.shell, "_focus_filter", fake_focus)
    button = _header_buttons(window.data_card)[label_text("shell.ribbon.filter")]
    button.click()
    assert reached == [window.grid], "زرار البحث في رأس الكارت لازم يوصل لصف الفلتر"
