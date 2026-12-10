"""A page with no table and a page nobody examined are different facts.

The extractor marks a page as examined when table detection ran on it, so a
report can say "no table on this page" in words instead of showing an empty list
that looks the same as a page that was never checked.
"""

from __future__ import annotations

from omni.extract.models import BBox, PageLayout, TableGrid


def _layout() -> PageLayout:
    return PageLayout(
        number=0,
        width=595.0,
        height=842.0,
        rotation=0,
        words=(),
        blocks=(),
        has_text=True,
        image_count=0,
    )


def test_a_page_nobody_examined_says_nothing() -> None:
    layout = _layout()
    assert layout.table_strategy is None, "an unexamined page must not claim 'no table'"
    assert layout.to_dict()["table_strategy"] is None


def test_a_page_checked_and_holding_no_table_says_none() -> None:
    layout = _layout()
    layout.tables_checked = True
    assert layout.tables == ()
    assert layout.table_strategy == "none"
    assert layout.to_dict()["table_strategy"] == "none"


def test_a_page_with_a_table_reports_how_it_was_found() -> None:
    layout = _layout()
    layout.tables_checked = True
    layout.tables = (
        TableGrid(
            page=0,
            bbox=BBox(0.0, 0.0, 100.0, 50.0),
            cells=[["a", "b"], ["1", "2"]],
            strategy="text",
            ruled=False,
        ),
    )
    assert layout.table_strategy == "text"
    assert layout.to_dict()["table_strategy"] == "text"
