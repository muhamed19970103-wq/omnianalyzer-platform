"""Small status pills: neutral, success, warning, danger, info."""

from __future__ import annotations

from PySide6.QtWidgets import QLabel, QSizePolicy, QWidget

from omni.ui.components.base import check_tone


class Badge(QLabel):
    """A short status word, coloured by tone."""

    def __init__(self, text: str, tone: str = "neutral", parent: QWidget | None = None) -> None:
        """Set the word and the tone it is painted with."""
        super().__init__(text, parent)
        self.setObjectName("badge")
        self.setProperty("tone", check_tone(tone))
        # The design sheets colour a badge by its badge property, not its tone.
        mapped = {"success": "ok", "danger": "bad", "warning": "warn", "info": "info"}.get(tone)
        if mapped:
            self.setProperty("badge", mapped)
        self.setAccessibleName(text)
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)

    @property
    def tone(self) -> str:
        """Which tone this badge is painted with."""
        return str(self.property("tone"))
