"""Every button on the home screen does the thing its label says.

The lesson behind this file: the first Windows build opened fine and every
button looked dead, because the handlers only pushed a notification. These
tests press the buttons and require rows to arrive.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import duckdb
import pandas as pd
import pytest
import shiboken6

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QMessageBox

from omni.samples import payloads as sample_payloads
from omni.templates import as_payload as template_payloads
from omni.ui.app import create_app, main_window
from omni.ui.designer import first_numeric_column, numeric_frame
from omni.ui.grid import DuckTableModel
from omni.ui.shell import controller as controller_module
from omni.ui.shell import import_screen as import_screen_module
from omni.ui.shell.home import QUICK_ACTIONS


@pytest.fixture(scope="module", autouse=True)
def qt_app() -> Any:
    """One QApplication for every test in this file."""
    return create_app([])


@pytest.fixture(autouse=True)
def no_modal_dialogs(monkeypatch: Any) -> list[tuple[Any, ...]]:
    """No test may ever block on a real dialog; the calls are recorded instead."""
    seen: list[tuple[Any, ...]] = []
    monkeypatch.setattr(
        QMessageBox, "critical", staticmethod(lambda *args, **_kwargs: seen.append(args))
    )
    return seen


def _window() -> Any:
    """A real window with a shell, holding two rows of its own."""
    connection = duckdb.connect()
    connection.execute("CREATE TABLE src AS SELECT * FROM (VALUES (1, 'أ'), (2, 'ب')) t(id, name)")
    frame = connection.execute("SELECT * FROM src").df()
    return main_window(
        DuckTableModel(connection, "src"),
        frame=frame,
        dataset_label="قبل",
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


def test_clicking_a_sample_project_loads_its_rows(tmp_path: Path, monkeypatch: Any) -> None:
    monkeypatch.setenv("OMNI_APP_DATA", str(tmp_path / "appdata"))
    window = _window()
    shell = window.shell
    sample = shell.samples[0]
    shell.home.sample_buttons[str(sample["id"])].click()
    shell.wait_for_load()
    assert window.grid.model().rowCount() > 0
    assert (tmp_path / "appdata" / "samples" / str(sample["id"])).is_dir()
    # الكارت هو اللي بيتبويب دلوقتي، والجدول جواه؛ الشرط القديم كان بيثبّت
    # إن التبويب نفسه هو الجدول، وده اتغيّر مع قشرة التصميم.
    assert window.tabs.currentWidget() is window.data_card, "the data must come to the front"
    assert window.data_card.isAncestorOf(window.grid)
    assert not shell.home.empty.isVisible(), "the empty state must go once data is loaded"


def test_the_open_button_asks_for_a_file_and_loads_it(tmp_path: Path, monkeypatch: Any) -> None:
    data = tmp_path / "بيانات.csv"
    data.write_text("الشهر,المبلغ\nيناير,10\nفبراير,20\nمارس,30\n", encoding="utf-8")
    asked: list[str] = []

    def fake_dialog(*_args: Any, **_kwargs: Any) -> tuple[str, str]:
        asked.append("asked")
        return str(data), ""

    monkeypatch.setattr(controller_module.QFileDialog, "getOpenFileName", staticmethod(fake_dialog))
    window = _window()
    window.shell.home.buttons["open"].click()
    window.shell.wait_for_load()
    assert asked, "the open button never asked for a file"
    assert window.grid.model().rowCount() == 3
    assert "بيانات.csv" in window.windowTitle()


def test_the_import_screen_button_loads_the_path_it_was_given(tmp_path: Path) -> None:
    data = tmp_path / "مبيعات.tsv"
    data.write_text("الصنف\tالكمية\nأ\t1\nب\t2\n", encoding="utf-8")
    window = _window()
    window.shell.import_screen.path_field.setText(str(data))
    window.shell.import_screen.import_button.click()
    assert window.grid.model().rowCount() == 2


def test_the_other_home_buttons_switch_tabs_instead_of_doing_nothing() -> None:
    window = _window()
    shell = window.shell
    shell.home.buttons["import"].click()
    assert window.tabs.currentWidget() is shell.import_screen
    shell.home.buttons["template"].click()
    assert window.tabs.currentWidget() is shell.templates


def test_the_demo_button_opens_the_first_sample(tmp_path: Path, monkeypatch: Any) -> None:
    monkeypatch.setenv("OMNI_APP_DATA", str(tmp_path / "appdata"))
    window = _window()
    window.shell.home.buttons["demo"].click()
    assert window.grid.model().rowCount() > 0


def _is_valid(widget: object) -> bool:
    """Whether Qt still holds the object behind this Python name."""
    return bool(shiboken6.isValid(widget))


def test_a_broken_file_shows_a_dialog_instead_of_nothing(
    tmp_path: Path, no_modal_dialogs: list[tuple[Any, ...]]
) -> None:
    # A workbook that is not a zip fails on every platform. A text file with odd
    # bytes does not: DuckDB reads what it can and the platform's decoder decides
    # whether that is an error, so the same test would measure different things on
    # Windows and on Linux.
    bad = tmp_path / "خربان.xlsx"
    bad.write_bytes(b"this is not a workbook")
    window = _window()
    window.shell.load_path(bad)
    window.shell.wait_for_load()
    error = (window.shell.load_state or {}).get("error")
    loader = window.shell.loader
    running = getattr(loader, "is_running", lambda: None)()
    assert error, (
        "the load neither landed nor failed: the worker's signal never reached the "
        f"window (state {window.shell.load_state}, window id {id(window)}, "
        f"isValid {_is_valid(window)}, loader running {running})"
    )
    assert no_modal_dialogs, f"the load failed ({error}) and no dialog was shown"
    headline, detail = no_modal_dialogs[0][1], no_modal_dialogs[0][2]
    assert headline, f"the dialog did not name the file: {headline}"
    assert "خربان" in headline, f"the dialog did not name the file: {headline}"
    # What the user reads is a sentence, never an exception type or a traceback.
    assert detail, f"the dialog did not carry an Arabic reason: {detail}"
    assert "\u0600" <= max(detail, key=ord) <= "\u06ff", (
        f"the dialog did not carry an Arabic reason: {detail}"
    )
    for leak in ("Traceback", "Error", "Exception", "duckdb", "\u200b"):
        assert leak not in detail, f"the dialog leaked {leak!r} to the user: {detail}"
    assert window.grid.model().rowCount() == 2, "a failed load must not wipe what was on screen"


def test_loading_a_second_file_does_not_drop_the_first_table(tmp_path: Path) -> None:
    window = _window()
    data = tmp_path / "تاني.csv"
    data.write_text("a,b\n1,2\n", encoding="utf-8")
    facts = window.load_path(data)
    assert facts["rows"] == 1
    tables = {
        str(row[0])
        for row in window.grid.model()
        .connection.execute("SELECT table_name FROM information_schema.tables")
        .fetchall()
    }
    assert {"src", "src_2"} <= tables


def test_every_home_button_exists_and_is_connected() -> None:
    window = _window()
    assert set(window.shell.home.buttons) == {role for role, _text, _kind in QUICK_ACTIONS}
    assert window.shell.home.sample_buttons, "the sample card offered no button at all"


def test_a_template_lands_on_the_design_tab_with_its_cards() -> None:
    """The button used to turn orange and change nothing on screen."""
    window = _window()
    gallery = window.shell.templates
    assert gallery is not None
    first = window.shell.templates_payload[0]
    gallery.buttons[str(first["id"])].click()
    assert window.tabs.currentWidget() is window.designer_scroll
    assert len(window.designer.canvas.widgets) == len(first["design"]["cards"])


def test_the_import_screen_has_a_real_file_picker(tmp_path: Path, monkeypatch: Any) -> None:
    data = tmp_path / "ملف.csv"
    data.write_text("a,b\n1,2\n", encoding="utf-8")
    picked: list[str] = []

    def fake_dialog(*_args: Any, **_kwargs: Any) -> tuple[str, str]:
        picked.append("asked")
        return str(data), ""

    monkeypatch.setattr(
        import_screen_module.QFileDialog, "getOpenFileName", staticmethod(fake_dialog)
    )
    window = _window()
    window.shell.import_screen.browse_button.click()
    assert picked, "the file button never asked for a file"
    assert window.shell.import_screen.path_field.text() == str(data)


def test_the_design_tab_draws_every_card_without_a_visible_error(tmp_path: Path) -> None:
    """The first Windows build showed a validation dump and empty boxes.

    A card that cannot draw now says one short Arabic line and nothing else, so
    this test requires silence: every card holds a picture, no card carries text.
    """
    window = _window()
    gallery = window.shell.templates
    assert gallery is not None
    first = window.shell.templates_payload[0]
    gallery.buttons[str(first["id"])].click()
    window.resize(1440, 900)
    window.show()
    create_app([]).processEvents()
    cards = window.designer.canvas.widgets
    assert cards, "the design tab held no card at all"
    assert [card.picture.text() for card in cards] == [""] * len(cards)
    for card in cards:
        picture = card.picture.pixmap()
        assert picture is not None
        assert not picture.isNull(), card.title.text()
    shot = tmp_path / "design-tab.png"
    assert window.designer_scroll.grab().save(str(shot))
    assert shot.stat().st_size > 5000, "the design tab rendered as an empty rectangle"


def test_a_text_column_is_not_offered_to_the_renderer() -> None:
    """Text that looks like a number is converted; a label column stays a label."""
    frame = pd.DataFrame({"الاسم": ["أ", "ب"], "المبلغ": ["1,250.50", "300"]})
    cleaned = numeric_frame(frame)
    assert cleaned["المبلغ"].tolist() == [1250.5, 300.0]
    assert cleaned["الاسم"].tolist() == ["أ", "ب"]
    assert first_numeric_column(cleaned) == "المبلغ"


def test_the_preview_search_narrows_the_rows_and_clears_back() -> None:
    """بحث المعاينة بيشتغل على الصفوف المحمّلة، والمسح بيرجّعها كلها."""
    window = _window()
    home = window.shell.home
    total = home.preview_table.model.rowCount()
    assert total >= 2, "the preview loaded no rows to search"
    first_cell = str(home.preview_table.rows[0][0])
    home.preview_search.setText(first_cell)
    create_app([]).processEvents()
    narrowed = home.preview_table.model.rowCount()
    assert 0 < narrowed <= total
    assert all(
        any(first_cell.lower() in str(cell).lower() for cell in row)
        for row in home.preview_table.rows
    ), "the search kept a row that does not hold the word"
    home.preview_search.setText("")
    create_app([]).processEvents()
    assert home.preview_table.model.rowCount() == total


def test_the_preview_columns_menu_hides_and_shows_a_column() -> None:
    """«أعمدة» بتخفي عمود وترجّعه، وعناصرها بعدد أعمدة المعاينة."""
    window = _window()
    home = window.shell.home
    columns = home._preview_columns
    assert columns, "the preview has no columns"
    assert [action.text() for action in home._column_actions] == columns
    home._column_actions[0].setChecked(False)
    create_app([]).processEvents()
    assert home.preview_table.view.isColumnHidden(0)
    home._column_actions[0].setChecked(True)
    create_app([]).processEvents()
    assert not home.preview_table.view.isColumnHidden(0)
