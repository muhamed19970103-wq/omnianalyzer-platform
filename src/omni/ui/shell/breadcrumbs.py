"""Where you are, and the way back up."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QWidget

from omni.ui.tokens import load_tokens

SEPARATOR = "/"


class Breadcrumbs(QWidget):
    """A row of clickable segments from the project down to the open screen."""

    segment_clicked = Signal(str)

    def __init__(self, theme_name: str = "light", parent: QWidget | None = None) -> None:
        """Build an empty trail."""
        super().__init__(parent)
        self.setObjectName("Breadcrumbs")
        self.theme_name = theme_name
        self._tokens = load_tokens(theme_name)
        self._path: list[tuple[str, str]] = []
        self.buttons: list[QPushButton] = []
        self._layout = QHBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(self._tokens.space["xs"])
        self._layout.addStretch(1)

    @property
    def path(self) -> list[tuple[str, str]]:
        """The current trail as (label, role) pairs."""
        return list(self._path)

    def set_path(self, path: list[tuple[str, str]]) -> None:
        """Replace the trail; the last segment is the screen you are on."""
        self._path = list(path)
        for button in self.buttons:
            button.deleteLater()
        self.buttons.clear()
        while self._layout.count():
            item = self._layout.takeAt(0)
            if item is None:
                continue
            widget = item.widget()
            if widget is not None and widget not in self.buttons:
                widget.deleteLater()
        for position, (label, role) in enumerate(self._path):
            button = QPushButton(label, self)
            button.setObjectName("Current" if position == len(self._path) - 1 else "crumb")
            button.setFlat(True)
            button.clicked.connect(
                lambda _checked=False, role=role: self.segment_clicked.emit(role)
            )
            self.buttons.append(button)
            self._layout.addWidget(button)
            if position < len(self._path) - 1:
                self._layout.addWidget(QLabel(SEPARATOR, self))
        self._layout.addStretch(1)

    def labels(self) -> list[str]:
        """The labels currently shown."""
        return [button.text() for button in self.buttons]
