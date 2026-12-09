"""From a bar back to the rows behind it: the inspector that ends the argument."""

from __future__ import annotations

from typing import Any

import duckdb
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from omni.ui.theme import highlight_colour
from omni.viz.aggregate import identifier

__all__ = ["SourceInspector"]

MAX_ROWS = 200
HIGHLIGHT_COLOUR = highlight_colour()


def highlight_pixmap(image: str, box: tuple[float, float, float, float]) -> QPixmap:
    """The chart picture with a box drawn around the chosen category."""
    pixmap = QPixmap(str(image))
    if pixmap.isNull():
        return pixmap
    painter = QPainter(pixmap)
    painter.setPen(QPen(QColor(HIGHLIGHT_COLOUR), 3))
    painter.drawRect(QRectF(box[0], box[1], box[2] - box[0], box[3] - box[1]))
    painter.end()
    return pixmap


class SourceInspector(QWidget):
    """Pick a value a chart shows, and read the exact rows that produced it."""

    def __init__(
        self,
        connection: duckdb.DuckDBPyConnection,
        source: str = "src",
        *,
        value_field: str,
        category_field: str,
        parent: Any = None,
    ) -> None:
        """Bind the inspector to a view and the two columns a chart uses."""
        super().__init__(parent)
        self._connection = connection
        self._source = identifier(source)
        self._value_field = identifier(value_field)
        self._category_field = identifier(category_field)
        self._category_name = category_field
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.value = QComboBox(self)
        self.value.addItems([str(item) for item in self.categories()])
        self.button = QPushButton("اعرض الصفوف المصدرية", self)
        self.button.clicked.connect(self.show_rows)
        self.summary = QLabel("اختر قيمة من الرسم لعرض صفوفها.", self)
        self.summary.setObjectName("headline")
        self.table = QTableWidget(self)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.table.verticalHeader().setVisible(False)
        self.table.setMinimumHeight(352)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        row = QHBoxLayout()
        row.addWidget(self.value)
        row.addWidget(self.button)
        layout = QVBoxLayout(self)
        layout.addLayout(row)
        layout.addWidget(self.summary)
        layout.addWidget(self.table, 1)
        self.last_count = 0

    def categories(self) -> list[Any]:
        """The distinct values a chart would put on its category axis."""
        rows = self._connection.execute(
            f"SELECT DISTINCT {self._category_field} FROM {self._source} "  # noqa: S608
            f"ORDER BY {self._category_field} LIMIT 50"
        ).fetchall()
        return [row[0] for row in rows]

    def rows_for(self, value: Any, limit: int = MAX_ROWS) -> list[tuple[Any, ...]]:
        """The source rows carrying one category value."""
        return self._connection.execute(
            f"SELECT * FROM {self._source} WHERE {self._category_field} = ? LIMIT ?",  # noqa: S608
            [value, limit],
        ).fetchall()

    def show_rows(self) -> int:
        """Fill the table with the rows behind the chosen value."""
        value = self.value.currentText()
        match = self._match(value)
        rows = self.rows_for(match)
        counted = self._connection.execute(
            f"SELECT count(*) FROM {self._source} WHERE {self._category_field} = ?",  # noqa: S608
            [match],
        ).fetchone()
        total = int(counted[0]) if counted else 0
        described = (
            self._connection.execute(
                f"SELECT * FROM {self._source} LIMIT 0"  # noqa: S608
            ).description
            or []
        )
        columns = [str(column[0]) for column in described]
        self.table.setColumnCount(len(columns))
        self.table.setHorizontalHeaderLabels(columns)
        self.table.setRowCount(len(rows))
        for row_index, row in enumerate(rows):
            for column_index, cell in enumerate(row):
                self.table.setItem(
                    row_index, column_index, QTableWidgetItem("" if cell is None else str(cell))
                )
        self.last_count = total
        self.summary.setText(
            f"{self._category_name} = {match}: {total:,} صفًا في المصدر، يُعرض منها {len(rows):,}"
        )
        return total

    def _match(self, text: str) -> Any:
        """The category value the query can compare, typed as the column is."""
        for candidate in self.categories():
            if str(candidate) == text:
                return candidate
        return text
