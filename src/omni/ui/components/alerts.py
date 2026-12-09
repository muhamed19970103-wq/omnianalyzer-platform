"""Inline messages that stay on the screen until dismissed."""

from __future__ import annotations

from PySide6.QtWidgets import QHBoxLayout, QLabel, QWidget

from omni.ui.components.base import TokenFrame, check_tone
from omni.ui.components.buttons import Button


class Alert(TokenFrame):
    """A tone-coloured message with an optional dismiss button."""

    def __init__(
        self,
        text: str,
        tone: str = "info",
        dismissible: bool = True,
        theme_name: str = "light",
        parent: QWidget | None = None,
    ) -> None:
        """Build the message and, when asked, its dismiss button."""
        super().__init__(theme_name, parent)
        self.setObjectName("alert")
        self.setProperty("tone", check_tone(tone))
        self.message = QLabel(text, self)
        self.message.setObjectName("alertText")
        self.message.setWordWrap(True)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(
            self.tokens.space["sm"],
            self.tokens.space["sm"],
            self.tokens.space["sm"],
            self.tokens.space["sm"],
        )
        layout.setSpacing(self.tokens.space["sm"])
        layout.addWidget(self.message, 1)
        if dismissible:
            self.dismiss = Button("إخفاء", kind="ghost", size="sm", parent=self)
            self.dismiss.clicked.connect(self.hide)
            layout.addWidget(self.dismiss)

    @property
    def tone(self) -> str:
        """Which tone this alert is painted with."""
        return str(self.property("tone"))

    @property
    def text(self) -> str:
        """The message shown."""
        return self.message.text()
