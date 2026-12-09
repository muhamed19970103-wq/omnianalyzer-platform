"""Ctrl+K: one box over every command the window already declares."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import QDialog, QLineEdit, QListWidget, QListWidgetItem, QVBoxLayout, QWidget

from omni.branding.catalog import t
from omni.ui.tokens import load_tokens


def collect_actions(window: QWidget) -> list[QAction]:
    """Every action reachable from a window, its toolbars and its menus."""
    found: list[QAction] = []
    seen: set[int] = set()
    candidates: list[QAction] = list(window.actions())
    for child in window.findChildren(QWidget):
        actions = getattr(child, "actions", None)
        if callable(actions):
            candidates.extend(actions())
    for action in candidates:
        key = id(action)
        if key in seen or action.text().strip() == "":
            continue
        seen.add(key)
        found.append(action)
    return found


class CommandPalette(QDialog):
    """A filterable list of the window's actions; Enter runs the first match."""

    def __init__(self, window: QWidget, theme_name: str = "light") -> None:
        """Collect the window's actions and build the box."""
        super().__init__(window)
        self.setObjectName("commandPalette")
        self.setWindowTitle(t("shell.common.command_palette"))
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.theme_name = theme_name
        self._tokens = load_tokens(theme_name)
        self._actions = collect_actions(window)
        self.field = QLineEdit(self)
        self.field.setPlaceholderText(t("shell.palette.placeholder"))
        self.list = QListWidget(self)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(
            self._tokens.space["md"],
            self._tokens.space["md"],
            self._tokens.space["md"],
            self._tokens.space["md"],
        )
        layout.addWidget(self.field)
        layout.addWidget(self.list)
        self.field.textChanged.connect(self.set_query)
        self.field.returnPressed.connect(self.activate)
        self.list.itemActivated.connect(lambda _item: self.activate())
        self.resize(520, 420)
        self.set_query("")

    @property
    def commands(self) -> list[QAction]:
        """Every action the palette can run."""
        return list(self._actions)

    def set_query(self, text: str) -> list[QAction]:
        """Show the actions whose name or key contains the typed text."""
        needle = text.strip().lower()
        self.list.clear()
        shown: list[QAction] = []
        for action in self._actions:
            label = self.label_for(action)
            if needle and needle not in label.lower():
                continue
            item = QListWidgetItem(label)
            item.setData(Qt.ItemDataRole.UserRole, id(action))
            self.list.addItem(item)
            shown.append(action)
        if shown:
            self.list.setCurrentRow(0)
        return shown

    def label_for(self, action: QAction) -> str:
        """The action's name with its key beside it."""
        shortcut = action.shortcut().toString(QKeySequence.SequenceFormat.NativeText)
        return f"{action.text()}\t{shortcut}" if shortcut else action.text()

    def visible_labels(self) -> list[str]:
        """What the list currently shows."""
        return [self.list.item(row).text() for row in range(self.list.count())]

    def activate(self, row: int | None = None) -> QAction | None:
        """Run the chosen action and close, or do nothing when the list is empty."""
        index = self.list.currentRow() if row is None else row
        if index < 0 or index >= self.list.count():
            return None
        wanted = self.list.item(index).data(Qt.ItemDataRole.UserRole)
        for action in self._actions:
            if id(action) == wanted:
                self.accept()
                action.trigger()
                return action
        return None
