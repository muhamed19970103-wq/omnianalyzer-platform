"""Table behaviour the grid needs: numbers that line up in columns."""

from __future__ import annotations

from PySide6.QtCore import QModelIndex, QPersistentModelIndex
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QStyledItemDelegate, QStyleOptionViewItem, QWidget


class NumericDelegate(QStyledItemDelegate):
    """Paints numeric cells with tabular figures so digits line up.

    Arabic-Indic digits stay Arabic-Indic; only their advance width becomes
    uniform, which is what makes a column of amounts readable.
    """

    def __init__(self, parent: QWidget | None = None) -> None:
        """Build the tabular font once."""
        super().__init__(parent)
        self._font = QFont()
        self._font.setFeature(QFont.Tag("tnum"), 1)

    @property
    def numeric_font(self) -> QFont:
        """The font with the tabular-figures feature switched on."""
        return QFont(self._font)

    def initStyleOption(  # noqa: N802 - the name Qt calls
        self,
        option: QStyleOptionViewItem,
        index: QModelIndex | QPersistentModelIndex,
    ) -> None:
        """Hand Qt the tabular font for numeric cells."""
        super().initStyleOption(option, index)
        value = index.data()
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            option.font = self.numeric_font
