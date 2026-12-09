"""The chrome numbers are read from the token file, not typed into a screen.

Every height in the design is one name in ``tokens.final.json`` and the same
name in the ``tokens.json`` the screens read. These tests read the file from
disk and then ask the widgets what they actually got, so a number typed at a
call site fails here instead of showing up as a two-pixel difference on screen.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Final

import pytest
from PySide6.QtWidgets import QTableView

from omni.ui import b_theme
from omni.ui.app import create_app
from omni.ui.shell.b_shell import SideNav, apply_table_metrics, table_metrics
from omni.ui.views import dashboards

THEME: Final[Path] = Path(b_theme.__file__).resolve().parent / "assets" / "theme"

#: name in the design file -> the number the design approved
APPROVED: Final[dict[str, int]] = {
    "titlebar_h": 30,
    "project_bar_h": 46,
    "steps_bar_h": 30,
    "ribbon_tabs_h": 24,
    "ribbon_body_h": 64,
    "sidebar_w": 208,
    "status_bar_h": 24,
    "table_header_h": 27,
    "table_row_h": 26,
    "row_with_chip_h": 33,
    "row_two_line_h": 40,
    "card_header_h": 28,
    "card_header_two_line_h": 42,
    "kpi_card_h": 60,
    "kpi_card_3line_h": 74,
    "section_tabs_h": 36,
    "line_px": 14,
}


@pytest.fixture(scope="module", autouse=True)
def _app() -> Any:
    """One application for the widgets these tests build."""
    return create_app([])


def _design() -> dict[str, Any]:
    return json.loads((THEME / "tokens.final.json").read_text(encoding="utf-8"))["metrics"]


def _served() -> dict[str, Any]:
    return json.loads((THEME / "tokens.json").read_text(encoding="utf-8"))["metrics"]


@pytest.mark.parametrize(("name", "expected"), sorted(APPROVED.items()))
def test_the_design_file_carries_the_approved_number(name: str, expected: int) -> None:
    """The design file itself says so, read from disk rather than from memory."""
    assert _design()[name] == expected


@pytest.mark.parametrize(("name", "expected"), sorted(APPROVED.items()))
def test_the_file_the_screens_read_carries_it_too(name: str, expected: int) -> None:
    """The served file has the same number under the same flat name."""
    assert _served()[name] == expected


def test_the_nested_names_are_derived_from_the_flat_ones() -> None:
    """Both shapes agree, so a screen reading either one gets the design's number."""
    served = _served()
    assert served["project_bar_height"] == served["project_bar_h"] == 46
    assert served["card_header_height"] == served["card_header_h"] == 28
    assert served["sidebar_width"] == served["sidebar_w"] == 208
    assert served["table"]["row_height"] == served["table_row_h"] == 26
    assert served["table"]["header_height"] == served["table_header_h"] == 27
    assert served["table"]["row_with_chip_height"] == served["row_with_chip_h"] == 33
    assert served["table"]["row_two_line_height"] == served["row_two_line_h"] == 40


def test_the_dashboard_frames_read_those_numbers() -> None:
    """The screen's frame heights are the file's numbers, not constants of its own."""
    served = _served()
    assert served["project_bar_h"] == dashboards.PROJECT_BAR_HEIGHT
    assert served["ribbon_tabs_h"] == dashboards.TABS_BAR_HEIGHT
    assert served["table_filter_row_h"] == dashboards.CHIPS_BAR_HEIGHT
    assert served["kpi_card_h"] == dashboards.KPI_ROW_HEIGHT
    assert served["card_header_h"] == dashboards.CARD_HEAD_HEIGHT
    assert served["status_bar_h"] == dashboards.STATUS_BAR_HEIGHT


def test_the_side_bar_is_the_token_width() -> None:
    """The rail is 208 from the file, and its collapsed width comes from there too."""
    nav = SideNav()
    assert nav.width() == _served()["sidebar_w"] == 208


def test_the_table_helper_sizes_header_and_rows_from_the_tokens() -> None:
    """A table handed to the helper gets 27 and 26, and 33 or 40 when asked."""
    served = _served()
    view = QTableView()
    assert apply_table_metrics(view) == {"header": 27, "row": 26}
    assert view.horizontalHeader().height() == served["table_header_h"]
    assert view.verticalHeader().defaultSectionSize() == served["table_row_h"]
    assert apply_table_metrics(view, chip=True)["row"] == served["row_with_chip_h"] == 33
    assert apply_table_metrics(view, two_line=True)["row"] == served["row_two_line_h"] == 40
    assert table_metrics()["total"] == served["table_total_row_h"]


def test_the_grid_reads_the_table_numbers_too() -> None:
    """The data grid is sized by the same names, so no table can drift."""
    from omni.ui import grid as grid_module  # noqa: PLC0415 - only this test needs it

    text = Path(grid_module.__file__).read_text(encoding="utf-8")
    assert "table_header_h" in text, "the grid sizes its header from something else"
    assert 'metrics["header_height"]' not in text, "a header height that is not a token name"
