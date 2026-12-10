"""The project bar names the open file and counts it, from the table it is showing."""

from __future__ import annotations

import os

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from omni import desktop
from omni.ui.widgets.chrome import metrics


@pytest.fixture(scope="module")
def window():
    """One real window on a sample project, loaded the way the app loads one."""
    app, built, facts = desktop.build_window(["--check"])
    built.shell._after_load(facts)
    built.show()
    for _ in range(3):
        app.processEvents()
    yield built, facts
    built.close()


def test_the_project_bar_is_on_the_window(window) -> None:
    built, _facts = window
    bar = getattr(built.shell, "project_bar", None)
    assert bar is not None, "the design's project bar is built and not added"
    assert bar.isVisible()


def test_the_bar_names_the_open_file_and_counts_its_rows(window) -> None:
    built, facts = window
    bar = built.shell.project_bar
    assert bar.title.text() == str(facts["dataset"])
    texts = [chip.text() for chip in bar.chips]
    assert any(f"{facts['rows']:,}" in text for text in texts), texts
    assert len(bar.chips) >= 2


def test_the_bar_takes_its_height_from_the_design_token(window) -> None:
    built, _facts = window
    assert built.shell.project_bar.height() == metrics()["project"]


def test_loading_another_table_rewrites_the_bar(window) -> None:
    built, _facts = window
    bar = built.shell.project_bar
    before = [chip.text() for chip in bar.chips]
    built.shell.update_project_bar({"dataset": "ملف تاني", "rows": 7})
    assert bar.title.text() == "ملف تاني"
    assert any("7" in chip.text() for chip in bar.chips)
    assert [chip.text() for chip in bar.chips] != before
