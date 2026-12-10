"""Every command in the bar names the thing it acts on."""

from __future__ import annotations

import os

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QToolBar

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


def test_no_command_is_named_after_a_web_browser(window) -> None:
    """«متصفح» في العربي معناها براوزر الويب، والأمر ده بيفتح كتالوج المشروع."""
    built, _facts = window
    bar = built.findChild(QToolBar, "commandBar")
    assert bar is not None
    texts = [action.text() for action in bar.actions()]
    assert not any("متصفح" in text for text in texts), texts
    assert any("الكتالوج" in text for text in texts), texts


def test_every_command_says_what_it_does_on_hover(window) -> None:
    """الاسم قصير، فالتلميح لازم يقول على إيه الأمر بيعمل."""
    built, _facts = window
    bar = built.findChild(QToolBar, "commandBar")
    assert bar is not None
    named = [a for a in bar.actions() if a.text() and not a.isSeparator()]
    assert named
    for action in named:
        assert action.toolTip().strip(), action.text()
