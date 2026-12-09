"""Buttons: four kinds, two sizes, one look per theme."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QPushButton, QWidget

from omni.ui.components.base import check_kind


class Button(QPushButton):
    """A button whose kind is a property the stylesheet paints.

    Kinds: primary (one per screen), secondary, ghost (toolbars), danger
    (destructive). Sizes: ``md`` and ``sm``.
    """

    def __init__(
        self,
        text: str,
        kind: str = "secondary",
        size: str = "md",
        parent: QWidget | None = None,
    ) -> None:
        """Set the words, the kind and the size."""
        super().__init__(text, parent)
        self.setProperty("kind", check_kind(kind))
        self.setProperty("size", size if size in ("sm", "md") else "md")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleName(text)

    @property
    def kind(self) -> str:
        """Which visual kind this button is."""
        return str(self.property("kind"))
