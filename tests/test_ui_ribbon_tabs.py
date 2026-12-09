"""Every ribbon tab must change what is on screen.

The five tabs at the top are the window's only tab strip, so a tab that does
nothing is a dead control on the first screen a reader sees. These tests click
each one and compare the window as drawn before and after, and they check that
nothing sits on top of the strip to swallow the click.
"""

from __future__ import annotations

import hashlib
import os
from typing import Any

import duckdb
import pandas as pd
import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QDockWidget, QPushButton

from omni.ui.app import main_window
from omni.ui.grid import DuckTableModel
from omni.ui.jobs import TaskRunner

PAGES = ("home", "data", "analysis", "review", "reports")


def _window() -> Any:
    frame = pd.DataFrame({"a": [1, 2, 3], "b": [4, 5, 6]})
    connection = duckdb.connect()
    connection.register("src", frame)
    window = main_window(DuckTableModel(connection, "src"), dataset_label="أ", with_shell=True)
    window.resize(1440, 900)
    window.show()
    QApplication.processEvents()
    return window


def _shot(window) -> str:
    image = window.grab().toImage()
    return hashlib.sha256(image.bits()).hexdigest()


def _tab_buttons(window) -> dict[str, QPushButton]:
    strip = window.shell.ribbon.tab_strip
    return {str(button.property("page")): button for button in strip.findChildren(QPushButton)}


def test_the_strip_has_all_five_tabs() -> None:
    """Five tabs, and each one is a real button the window can hit."""
    win = _window()
    buttons = _tab_buttons(win)
    assert set(buttons) == set(PAGES)
    for key, button in buttons.items():
        centre = button.mapTo(win, button.rect().center())
        hit = win.childAt(centre)
        assert hit is button, f"{key} is covered by {type(hit).__name__}"
    win.close()


def test_every_tab_changes_the_screen() -> None:
    """A click on each tab changes the pixels; none of the five is a no-op."""
    win = _window()
    buttons = _tab_buttons(win)
    seen: list[str] = []
    for key in PAGES:
        before = _shot(win)
        buttons[key].click()
        QApplication.processEvents()
        after = _shot(win)
        seen.append(after)
        assert after != before, f"the {key} tab changed nothing on screen"
    assert len(set(seen)) == len(PAGES), "two tabs drew the same screen"
    win.close()


def test_the_review_tab_opens_its_column() -> None:
    """Review has no page of its own: it opens the queue dock beside the screen."""
    win = _window()
    dock = win.shell.notifications_dock
    dock.setVisible(False)
    QApplication.processEvents()
    _tab_buttons(win)["review"].click()
    QApplication.processEvents()
    assert dock.isVisible(), "the review tab left its column closed"
    win.close()


def test_the_right_panels_start_closed_and_the_screen_keeps_its_width() -> None:
    """Open by default, the two right docks left every screen in a narrow column."""
    win = _window()
    for dock in win.findChildren(QDockWidget):
        if dock.objectName() in {"shellDock-provenancePopover", "shellDock-jobCenter"}:
            assert not dock.isVisible(), f"{dock.objectName()} opened by itself"
    central = win.centralWidget()
    assert central.width() > win.width() * 0.6, "the screen lost the window's width"
    win.close()


def test_the_job_centre_opens_when_a_job_starts() -> None:
    """Hidden until there is work: then the panel that reports it appears."""
    win = _window()
    dock = win.shell.jobs_dock
    assert not dock.isVisible()
    runner = TaskRunner(win)
    runner.start(lambda report, _cancelled: report(50))
    win.shell.track_job("قراءة ملف", runner)
    QApplication.processEvents()
    assert dock.isVisible(), "a started job was not shown"
    win.close()


def test_ctrl_tab_moves_between_screens() -> None:
    """The keyboard route to the next screen, which the Windows build lost."""
    win = _window()
    tabs = win.tabs
    first = tabs.currentIndex()
    assert win.shell.cycle_tab(1) != first, "Ctrl+Tab stayed on the same screen"
    assert tabs.currentIndex() != first
    assert win.shell.cycle_tab(-1) == first, "Ctrl+Shift+Tab did not come back"
    win.close()


def test_the_reports_tab_opens_something_with_no_templates() -> None:
    """A window built without report templates still answers the reports tab."""
    win = _window()
    dock = win.shell.notifications_dock
    dock.setVisible(False)
    QApplication.processEvents()
    tabs = win.tabs
    before = tabs.currentIndex()
    _tab_buttons(win)["reports"].click()
    QApplication.processEvents()
    opened_screen = tabs.currentIndex() != before
    assert opened_screen or dock.isVisible(), "reports opened nothing when no template existed"
    win.close()
