"""The ribbon: five tabs, one row of commands, and nothing that only looks wired.

Every button is pressed here and the effect is checked in the widget it claims to
change. A button that only raises a notification would pass a weaker test and
fail the reader, so none of these tests accept one.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import duckdb
import pandas as pd
import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from openpyxl import load_workbook
from PySide6.QtWidgets import QApplication, QFileDialog

from omni.ui import b_theme
from omni.ui.app import create_app, main_window
from omni.ui.grid import DuckTableModel


def model() -> DuckTableModel:
    """A small dataset, enough for the table commands to have something to act on."""
    frame = pd.DataFrame(
        {
            "finding": ["نقص مستندات", "خطأ تسجيل", "تأخر سداد", "فرق جرد"],
            "amount": [1200.5, -350.0, 98000.0, 42.0],
        }
    )
    connection = duckdb.connect()
    connection.register("src", frame)
    return DuckTableModel(connection, "src")


@pytest.fixture(scope="module", autouse=True)
def app():
    """One application for the whole module."""
    return create_app([])


@pytest.fixture
def window():
    """A window with the shell, and therefore the ribbon, installed."""
    win = main_window(model(), dataset_label="مجموعة تجريبية", with_shell=True)
    win.show()
    QApplication.instance().processEvents()
    yield win
    win.close()


def test_the_ribbon_has_the_design_five_tabs(window) -> None:
    """One tab per area of the work, and one page of commands behind each."""
    ribbon = window.shell.ribbon
    assert ribbon.pages() == ["home", "data", "analysis", "review", "reports"]
    assert [ribbon.tab(key).text() for key in ribbon.pages()] == [
        "الرئيسية",
        "البيانات",
        "التحليل",
        "المراجعة",
        "التقارير",
    ]
    assert ribbon.page() == "home"


def test_choosing_a_tab_shows_its_own_commands(window) -> None:
    """The body follows the tab, and only one page is on screen at a time."""
    ribbon = window.shell.ribbon
    home_page = ribbon.body.currentWidget()
    assert ribbon.set_page("data") is True
    assert ribbon.body.currentWidget() is not home_page
    assert ribbon.tab("data").isChecked() is True
    assert ribbon.tab("home").isChecked() is False
    assert ribbon.set_page("nowhere") is False, "an unknown tab changes nothing"
    assert ribbon.page() == "data"


def test_every_button_is_wired_to_the_command_line(window) -> None:
    """Each button carries a key, and pressing it sends that key.

    The shell's own handler is disconnected first, so this checks the button
    wiring alone: a button with no key behind it would send nothing.
    """
    ribbon = window.shell.ribbon
    ribbon.command.disconnect()
    fired: list[str] = []
    ribbon.command.connect(fired.append)
    try:
        for key, button in ribbon.buttons().items():
            button.click()
            assert fired[-1] == key
        assert fired == list(ribbon.buttons())
    finally:
        ribbon.command.connect(window.shell._on_ribbon_command)
    # 23: the dashboard button joined the ribbon in 88177f6, when the first
    # dashboard screen landed; this guard was left at the 22 it had before.
    # 24: export_report joined the table group beside the Excel export in the
    # report-export round, so the guard counts it too.
    # 25: cross_source joined the same group beside export_report when the
    # source-comparison screen was wired.
    # 26: dashboard_export joined the same table group when the dashboard became
    # exportable as one HTML page.
    assert len(fired) == 26


def test_the_theme_button_changes_the_mode(window) -> None:
    """A real switch, not a message about one."""
    ribbon = window.shell.ribbon
    before = window._theme_name
    ribbon.button("theme").click()
    assert window._theme_name != before
    assert window._theme_name in ("light", "dark")


def test_the_pin_button_turns_the_pinned_columns_off_and_back(window) -> None:
    """The design keeps two columns in sight; the button takes that away and returns it."""
    grid = window.grid
    assert grid.pinned_count == 2
    assert grid.pinned.isHidden() is False
    window.shell.ribbon.button("pin").click()
    assert grid.pinned_count == 0
    assert grid.pinned.isHidden() is True
    window.shell.ribbon.button("pin").click()
    assert grid.pinned_count == 2
    assert grid.pinned.isHidden() is False


def test_the_filter_button_puts_the_cursor_in_the_first_field(window) -> None:
    """Filtering starts where the reader types, not in a dialog."""
    window.shell.ribbon.button("filter").click()
    field = next(iter(window.grid.filter_row.fields().values()))
    assert field.hasFocus() or window.focusWidget() is field


def test_clear_filters_brings_every_row_back(window) -> None:
    """A filter that narrowed the table is undone by the button."""
    grid = window.grid
    whole = grid.model().rowCount()
    field = next(iter(grid.filter_row.fields().values()))
    field.setText("نقص")
    QApplication.instance().processEvents()
    assert grid.model().rowCount() < whole
    window.shell.ribbon.button("clear_filters").click()
    QApplication.instance().processEvents()
    assert grid.model().rowCount() == whole


def test_the_refresh_button_reads_the_table_again(window) -> None:
    """It drops what the view held and counts again, and says so in the status bar."""
    stats = window.grid.model().page_stats()
    before = stats["page_misses"]
    window.shell.ribbon.button("refresh").click()
    assert window.statusBar().currentMessage().startswith("أُعيد تحميل الجدول")
    window.grid.model().row_values(0)
    assert window.grid.model().page_stats()["page_misses"] == before + 1, (
        "the held page was dropped, so the row had to be read again"
    )


def test_the_row_buttons_move_the_table(window) -> None:
    """First and last row are one press away, and the index really moves."""
    grid = window.grid
    window.shell.ribbon.button("bottom").click()
    assert grid.currentIndex().row() == grid.model().rowCount() - 1
    window.shell.ribbon.button("top").click()
    assert grid.verticalScrollBar().value() == 0


def test_the_copy_button_copies_the_chosen_cell(window) -> None:
    """The clipboard holds the value, not a sentence about it."""
    grid = window.grid
    grid.setCurrentIndex(grid.model().index(0, 1))
    window.shell.ribbon.button("copy").click()
    expected = str(grid.model().raw_value(0, 1))
    assert QApplication.clipboard().text() == expected


def test_the_screen_buttons_open_their_screens(window) -> None:
    """Each screen the old tab strip offered is still one press away."""
    shell = window.shell
    assert shell._on_ribbon_command("home_screen") is True
    assert window.tabs.currentWidget() is shell.home
    assert shell._on_ribbon_command("import_screen") is True
    assert window.tabs.currentWidget() is shell.import_screen
    # This window carries no template gallery and no design screen, so those two
    # buttons answer honestly: nothing to open, and nothing opens.
    assert shell._on_ribbon_command("templates_screen") is (shell.templates is not None)
    assert shell._on_ribbon_command("design") is (window.designer_scroll is not None)
    assert shell._on_ribbon_command("pipeline") is (window.pipeline is not None)


def test_the_ribbon_tab_opens_the_data_screen(window) -> None:
    """Choosing البيانات shows the table, so the tab does what a tab does."""
    window.shell.ribbon.set_page("data")
    QApplication.instance().processEvents()
    # الكارت هو اللي في التبويب دلوقتي، والجدول جواه.
    assert window.tabs.currentWidget() is window.data_card
    assert window.data_card.isAncestorOf(window.grid)


def test_the_review_column_comes_back_from_its_button(window) -> None:
    """Hiding a panel and asking for it again is a real change of state."""
    dock = window.shell.notifications_dock
    dock.setVisible(False)
    assert window.shell._on_ribbon_command("review_queue") is True
    assert dock.isVisible() is True


def test_the_import_button_asks_for_a_file(window, monkeypatch) -> None:
    """With no file chosen nothing is loaded, which is what the dialog answers."""
    monkeypatch.setattr(
        QFileDialog, "getOpenFileName", staticmethod(lambda *_args, **_kwargs: ("", ""))
    )
    before = window.grid.model().rowCount()
    assert window.shell._on_ribbon_command("import") is None
    assert window.grid.model().rowCount() == before


def test_the_export_button_writes_the_table_to_a_workbook(window, monkeypatch, tmp_path) -> None:
    """The rows on screen become a real .xlsx, and the file can be read back."""
    target = tmp_path / "الجدول.xlsx"
    monkeypatch.setattr(
        QFileDialog, "getSaveFileName", staticmethod(lambda *_a, **_k: (str(target), ""))
    )
    window.shell.ribbon.set_page("data")
    window.shell.ribbon.button("export").click()
    assert target.exists()
    assert target.stat().st_size > 0
    book = load_workbook(target, read_only=True)
    sheet = book.worksheets[0]
    rows = list(sheet.iter_rows(values_only=True))
    assert len(rows) >= window.grid.model().rowCount()
    assert "نقص مستندات" in str(rows)
    assert window.statusBar().currentMessage().startswith("صُدّر الجدول")


def test_the_old_tab_strip_is_gone_and_the_tabs_are_not(window) -> None:
    """The ribbon is the strip of tabs now, and every screen is still there."""
    assert window.tabs.tabBar().isVisible() is False
    titles = [window.tabs.tabText(index) for index in range(window.tabs.count())]
    assert "الرئيسية" in titles
    assert "البيانات" in titles


def test_the_ribbon_takes_its_sizes_from_the_tokens(window) -> None:
    """The ribbon's tabs and body are the design's numbers, whatever they are.

    The test reads the design file itself rather than naming 25 and 58: a test
    that repeats a number fails the day the design changes it, and says nothing
    about the widget.
    """
    design = json.loads(
        (Path(b_theme.__file__).parent / "assets" / "theme" / "tokens.final.json").read_text(
            encoding="utf-8"
        )
    )["metrics"]
    ribbon = window.shell.ribbon
    assert ribbon.tab_strip.height() == design["ribbon_tabs_h"]
    assert ribbon.body.height() == design["ribbon_body_h"]
    assert ribbon.height() == design["ribbon_tabs_h"] + design["ribbon_body_h"]
