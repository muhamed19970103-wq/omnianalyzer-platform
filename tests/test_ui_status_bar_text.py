"""The status bar counts what the reader is looking at."""

from __future__ import annotations

import os

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from omni import desktop


@pytest.fixture(scope="module")
def window():
    """One real window on a sample project."""
    app, built, facts = desktop.build_window(["--check"])
    built.shell._after_load(facts)
    built.show()
    for _ in range(3):
        app.processEvents()
    yield built, facts
    built.close()


def test_the_status_bar_counts_rows_and_columns_and_nothing_else(window) -> None:
    built, _facts = window
    text = built.status_text()
    assert "صفًا" in text
    assert "عمودًا" in text
    # وقت الجلب مللي ثانية كان بيظهر جنب عدد الصفوف: تشخيص مش رقم القارئ.
    assert "مللي" not in text
