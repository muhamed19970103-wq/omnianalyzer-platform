"""The design's ribbon: five tabs over one row of button groups.

Design B puts a dark strip of five tabs at the top of the window and, under it, a
58-pixel body of buttons gathered in groups with a caption. The body belongs to the
tab above it, so the reader sees one page of commands at a time.

Nothing here decides what a command means: every button carries a key, and the
window wires that key to something it already does. A button with no key behind
it would be a button that lies.
"""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from omni.ui import b_theme

__all__ = ["Ribbon", "RibbonGroup"]


def _metrics() -> dict[str, Any]:
    """The ribbon's own numbers, from the token file."""
    return dict(b_theme.tokens()["metrics"])


class RibbonButton(QToolButton):
    """One command: a caption, a tooltip and a key that the window answers."""

    def __init__(self, key: str, title: str, tooltip: str = "", parent: Any = None) -> None:
        """A flat button that fills its group's row."""
        super().__init__(parent)
        self.setObjectName("RibbonButton")
        self.key = key
        self.setText(title)
        self.setToolTip(tooltip or title)
        self.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAutoRaise(False)
        self.setFixedHeight(int(_metrics()["ribbon_height"]) - 20)


class RibbonGroup(QWidget):
    """A caption at the bottom and the buttons that belong to it above."""

    def __init__(self, title: str, parent: Any = None) -> None:
        """An empty group; the caller adds its buttons."""
        super().__init__(parent)
        self.setObjectName("ribbonGroup")
        self._buttons: dict[str, RibbonButton] = {}
        self._row = QHBoxLayout()
        self._row.setContentsMargins(8, 2, 8, 0)
        self._row.setSpacing(4)
        self.caption = QLabel(title, self)
        self.caption.setObjectName("RibbonGroupLabel")
        self.caption.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 2, 0, 2)
        layout.setSpacing(0)
        layout.addLayout(self._row, 1)
        layout.addWidget(self.caption)

    def add_button(self, key: str, title: str, tooltip: str = "") -> RibbonButton:
        """Add one command to the group."""
        button = RibbonButton(key, title, tooltip, self)
        self._buttons[key] = button
        self._row.addWidget(button)
        return button

    def button(self, key: str) -> RibbonButton:
        """The button carrying one key."""
        return self._buttons[key]

    def buttons(self) -> dict[str, RibbonButton]:
        """Every button in the group, by key."""
        return dict(self._buttons)

    def texts(self) -> list[str]:
        """What the buttons say, in the order they were added."""
        return [button.text() for button in self._buttons.values()]


class Ribbon(QWidget):
    """The strip of tabs and the body of groups under it."""

    command = Signal(str)
    page_changed = Signal(str)

    def __init__(self, parent: Any = None) -> None:
        """An empty ribbon; pages are added by name."""
        super().__init__(parent)
        self.setObjectName("Ribbon")
        # The strip runs the width of the window, so it asks the toolbar to
        # stretch it instead of shrinking to the width of its own buttons.
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        metrics = _metrics()
        self._tabs: dict[str, QPushButton] = {}
        self._pages: dict[str, QWidget] = {}
        self._rows: dict[str, QHBoxLayout] = {}
        self._page_key = ""
        self.tab_strip = QWidget(self)
        self.tab_strip.setObjectName("RibbonTabs")
        self.tab_strip.setFixedHeight(int(metrics["ribbon_tabs_height"]))
        self._tab_row = QHBoxLayout(self.tab_strip)
        self._tab_row.setContentsMargins(6, 0, 6, 0)
        self._tab_row.setSpacing(2)
        self._tab_row.addStretch(1)
        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        self.body = QStackedWidget(self)
        self.body.setObjectName("ribbonBody")
        self.body.setFixedHeight(int(metrics["ribbon_height"]))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.tab_strip)
        layout.addWidget(self.body)

    def add_page(self, key: str, title: str) -> QWidget:
        """Add a tab and the page that belongs to it, and hand the page back."""
        tab = QPushButton(title, self.tab_strip)
        tab.setObjectName("ribbonTab")
        # The key travels with the button so a test, or a screen registering
        # itself later, can name the tab it means.
        tab.setProperty("page", key)
        tab.setCheckable(True)
        tab.setCursor(Qt.CursorShape.PointingHandCursor)
        tab.clicked.connect(lambda _checked=False, page=key: self.set_page(page))
        self._group.addButton(tab)
        self._tab_row.addWidget(tab)
        page = QWidget(self.body)
        page.setObjectName("ribbonPage")
        row = QHBoxLayout(page)
        row.setContentsMargins(6, 0, 6, 0)
        row.setSpacing(0)
        row.addStretch(1)
        self.body.addWidget(page)
        self._tabs[key] = tab
        self._pages[key] = page
        self._rows[key] = row
        if not self._page_key:
            self.set_page(key)
        return page

    def add_group(self, page_key: str, title: str) -> RibbonGroup:
        """Add one captioned group of buttons to a page."""
        page = self._pages[page_key]
        layout = self._rows[page_key]
        group = RibbonGroup(title, page)
        # The stretch keeps the groups on the reading edge of a right-to-left row.
        layout.insertWidget(layout.count() - 1, group)
        separator = QWidget(page)
        separator.setObjectName("RibbonSeparator")
        separator.setFixedWidth(1)
        layout.insertWidget(layout.count() - 1, separator)
        return group

    def pages(self) -> list[str]:
        """The page keys, in tab order."""
        return list(self._pages)

    def page(self) -> str:
        """The page the reader is looking at."""
        return self._page_key

    def set_page(self, key: str) -> bool:
        """Show one page and mark its tab; a name nobody added changes nothing."""
        page = self._pages.get(key)
        tab = self._tabs.get(key)
        if page is None or tab is None:
            return False
        changed = key != self._page_key
        self._page_key = key
        self.body.setCurrentWidget(page)
        tab.setChecked(True)
        if changed:
            self.page_changed.emit(key)
        return True

    def tab(self, key: str) -> QPushButton:
        """The tab button of one page."""
        return self._tabs[key]

    def groups(self, page_key: str) -> list[RibbonGroup]:
        """The groups on one page, in the order they were added."""
        page = self._pages[page_key]
        return [
            child
            for child in page.children()
            if isinstance(child, RibbonGroup) and child.parent() is page
        ]

    def button(self, key: str) -> RibbonButton:
        """One button anywhere in the ribbon, by its key."""
        for page_key in self._pages:
            for group in self.groups(page_key):
                if key in group.buttons():
                    return group.button(key)
        raise KeyError(key)

    def buttons(self) -> dict[str, RibbonButton]:
        """Every button in the ribbon, by key."""
        found: dict[str, RibbonButton] = {}
        for page_key in self._pages:
            for group in self.groups(page_key):
                found.update(group.buttons())
        return found
