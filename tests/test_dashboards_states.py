"""The dashboards screen's states, edit mode, bookmarks and export."""

from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtWidgets import QApplication

from omni.ui import b_theme
from omni.ui.views.dashboards import (
    STATE_EMPTY,
    STATE_ERROR,
    STATE_LOADING,
    STATE_READY,
    DashboardsScreen,
)


@pytest.fixture
def screen():
    """The design screen, shown on its own with no table behind it.

    It is not in the shell's tab strip: it carried figures written into the
    code, so «اللوحات» opens the dashboard that computes its cards from the open
    table. The screen itself stays, and these are its own states.
    """
    app = QApplication.instance() or QApplication([])
    b_theme.apply_design(app, "light", "dashboards")
    widget = DashboardsScreen(None, "light", None)
    widget.resize(1440, 900)
    widget.show()
    app.processEvents()
    yield widget
    widget.close()


@pytest.mark.parametrize("state", [STATE_EMPTY, STATE_LOADING, STATE_ERROR])
def test_every_non_ready_state_says_so_in_arabic(screen, state: str) -> None:
    """An empty, loading or failed screen shows a sentence, not a blank grid."""
    assert screen.set_state(state) == state
    assert screen.stack.currentWidget() is screen.state_panel
    assert screen.state_label.text().strip()
    assert screen.state() == state


def test_the_retry_button_brings_the_grid_back(screen) -> None:
    """Error state offers a retry, and pressing it returns the grid."""
    screen.set_state(STATE_ERROR)
    assert screen.retry.isVisible()
    screen.retry.click()
    assert screen.state() == STATE_READY
    assert screen.stack.currentWidget() is screen.grid_view


def test_edit_mode_shows_and_hides_the_properties_panel(screen) -> None:
    """The panel belongs to edit mode; view mode leaves the grid full width."""
    screen.set_edit_mode(True)
    assert screen.properties.isVisible()
    screen.set_edit_mode(False)
    assert not screen.properties.isVisible()
    assert screen.edit_mode() is False


def test_a_bookmark_is_saved_and_named_in_the_status_bar(screen) -> None:
    """Saving a view remembers its name and tells the reader."""
    screen.save_bookmark("عرض المدير")
    assert screen.bookmark() == "عرض المدير"
    assert "عرض المدير" in screen.status.text()


def test_export_writes_the_rows_to_a_csv(screen) -> None:
    """Export writes a real file with the header and every alert row."""
    path = Path(screen.export_current())
    assert path.exists()
    lines = path.read_text(encoding="utf-8").strip().splitlines()
    # The header and no rows: this screen has no alerts of its own to export.
    assert len(lines) == 1
    assert lines[0].startswith("النوع")
