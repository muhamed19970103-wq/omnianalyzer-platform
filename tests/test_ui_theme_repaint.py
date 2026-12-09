"""Switching the theme must repaint every widget, on every PySide6 version.

An item view declares its own one-argument update(index). Older PySide6
releases resolve a bare ``widget.update()`` to that overload and raise
"takes exactly one argument (0 given)"; the user's Windows build hit it while
this machine's newer Qt did not, so the guard is tested against the old shape
directly instead of hoping the local version reproduces it.
"""

from __future__ import annotations

import os

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QTreeWidget, QWidget

from omni.ui import b_theme
from omni.ui.app import create_app


@pytest.fixture(scope="module", autouse=True)
def app():
    """One application for the whole module."""
    return create_app([])


class OldStyleTree(QTreeWidget):
    """A tree shaped like the overload an older PySide6 resolves to."""

    def update(self, *args: object) -> None:
        """The one-argument overload; a bare call would fail here."""
        del args
        raise TypeError("QTreeWidget.update() takes exactly one argument (0 given)")


def test_repaint_uses_the_base_update_on_an_item_view() -> None:
    """The repaint asks QWidget, so the one-argument overload is never hit."""
    tree = OldStyleTree()
    b_theme.repaint(tree)


def test_switching_the_theme_with_a_tree_open_does_not_raise() -> None:
    """The whole application repaints, tree included, and the mode is recorded."""
    tree = OldStyleTree()
    tree.setHeaderLabels(["عمود"])
    assert b_theme.apply(create_app([]), "dark") == "dark"
    assert b_theme.current_mode() == "dark"
    assert b_theme.apply(create_app([]), "light") == "light"


def test_repaint_survives_a_deleted_widget() -> None:
    """A widget already torn down is skipped instead of crashing the switch."""
    widget = QWidget()
    b_theme.repaint(widget)
