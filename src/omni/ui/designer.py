"""The dashboard designer: drag a chart onto the grid, edit it, see it live.

Every preview here is drawn by the same renderer the reports use, from the same
spec model, so what the designer shows is what a report would print.
"""

from __future__ import annotations

import json
import logging
import tempfile
from pathlib import Path
from typing import Any

import duckdb
import numpy as np
import pandas as pd
from PySide6.QtCore import QMimeData, QPoint, QSize, Qt, Signal
from PySide6.QtGui import QDrag, QPixmap
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QProgressBar,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from omni.branding.catalog import t
from omni.ui.inspector import SourceInspector
from omni.ui.jobs import JobCancelledError, TaskRunner
from omni.viz.models import Aggregate, Channel, ChartSpec, FieldRef, MarkType, Theme
from omni.viz.render import RenderError, render
from omni.viz.templates import DatasetContract, _spec

_LOGGER = logging.getLogger(__name__)
MIN_LAID_OUT_PX = 8
CARD_FAILED_TEXT = "مش قادر أرسم البطاقة — جرّب عمود أرقام تاني"


def numeric_frame(frame: pd.DataFrame) -> pd.DataFrame:
    """The frame with number-shaped text turned into numbers.

    A CSV column that holds "1,250.00" arrives as text, and the renderer divides
    and plots it: the conversion has to happen once, here, instead of failing on
    every card. A column with no numbers at all is left alone, because a label
    column is a label column.
    """
    cleaned = frame.copy()
    for name in cleaned.columns:
        column = cleaned[name]
        if column.dtype.kind in "ifu":
            continue
        text = column.astype(str).str.replace(",", "", regex=False)
        converted = pd.to_numeric(text, errors="coerce")
        if converted.notna().any():
            cleaned[name] = converted
    return cleaned


def first_numeric_column(frame: pd.DataFrame) -> str:
    """The first column that holds numbers, which is what a chart plots."""
    for name in frame.columns:
        if frame[name].dtype.kind in "ifu":
            return str(name)
    return ""


def date_columns(frame: pd.DataFrame) -> list[str]:
    """The columns whose every value the calendar grid can read as a day.

    The renderer takes a day as ``value[:10]`` parsed as a date, so a column is a
    date column exactly when every value parses that way. Nothing is inferred from
    the column's name.
    """
    found: list[str] = []
    for name in frame.columns:
        values = [str(value) for value in frame[name].tolist()]
        if not values:
            continue
        try:
            [np.datetime64(value[:10]) for value in values]
        except (TypeError, ValueError):
            continue
        found.append(str(name))
    return found


def first_date_column(frame: pd.DataFrame) -> str:
    """The first column that holds days, or empty."""
    found = date_columns(frame)
    return found[0] if found else ""


__all__ = ["MARKS", "ChartEditor", "ChartGallery", "DesignerCanvas", "DesignerPanel"]

MARK_MIME = "application/x-omni-mark"

MARKS: tuple[tuple[MarkType, str], ...] = (
    (MarkType.COLUMN, "أعمدة"),
    (MarkType.BAR, "أعمدة أفقية"),
    (MarkType.LINE, "خط"),
    (MarkType.AREA, "مساحة"),
    (MarkType.POINT, "نقاط"),
    (MarkType.HISTOGRAM, "توزيع"),
    (MarkType.HEATMAP, "خريطة حرارية"),
    (MarkType.WATERFALL, "شلال"),
    (MarkType.PARETO, "باريتو"),
    (MarkType.BOX, "صندوق"),
    (MarkType.VIOLIN, "كمان"),
    (MarkType.CONTROL_CHART, "ضبط إحصائي"),
    (MarkType.GAUGE, "مؤشر"),
    (MarkType.FUNNEL, "قمع"),
    (MarkType.CANDLESTICK, "شموع"),
    (MarkType.GANTT, "جانت"),
    (MarkType.SMALL_MULTIPLES, "لوحات متعددة"),
    (MarkType.TREEMAP, "خريطة شجرية"),
    (MarkType.SUNBURST, "شمسية هرمية"),
    (MarkType.SANKEY, "تدفق"),
    (MarkType.NETWORK, "شبكة علاقات"),
    (MarkType.MAP, "خريطة إحداثيات"),
    (MarkType.RADAR, "رادار"),
    (MarkType.CALENDAR_HEATMAP, "تقويم حراري"),
    (MarkType.BULLET, "مؤشر مستهدف"),
)

CHART_COLUMNS = 12
FACET_SIDES = 2
DESIGN_VERSION = 1
PARAMETER_MIN = "الحد الأدنى"
PARAMETER_MAX = "الحد الأقصى"
CARD_ROW_HEIGHT = 185


class ChartGallery(QListWidget):
    """The chart types a reader can drag onto the canvas."""

    def __init__(self, parent: Any = None) -> None:
        """Fill the gallery with every mark the renderer can draw."""
        super().__init__(parent)
        self.setDragEnabled(True)
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.setViewMode(QListWidget.ViewMode.IconMode)
        self.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.setMovement(QListWidget.Movement.Static)
        self.setWrapping(True)
        self.setFlow(QListWidget.Flow.LeftToRight)
        self.setGridSize(QSize(104, 32))
        for mark, label in MARKS:
            item = QListWidgetItem(label)
            item.setData(Qt.ItemDataRole.UserRole, mark.value)
            self.addItem(item)

    def startDrag(self, _supported_actions: Any) -> None:  # noqa: N802 - Qt API
        """Carry the mark's name to whatever it is dropped on."""
        item = self.currentItem()
        if item is None:
            return
        payload = QMimeData()
        payload.setData(MARK_MIME, str(item.data(Qt.ItemDataRole.UserRole)).encode())
        drag = QDrag(self)
        drag.setMimeData(payload)
        drag.exec(Qt.DropAction.CopyAction)


class WidgetCard(QFrame):
    """One chart tile on the canvas."""

    def __init__(self, mark: MarkType, title: str, parent: Any = None) -> None:
        """A card with a title and a picture area."""
        super().__init__(parent)
        self.mark = mark
        self.span = 1
        self.row = 0
        self.column = 0
        self.setFrameShape(QFrame.Shape.StyledPanel)
        self.setMinimumSize(200, 170)
        self._image: QPixmap | None = None
        self.title = QLabel(title, self)
        self.title.setObjectName("headline")
        self.picture = QLabel(self)
        self.picture.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout = QVBoxLayout(self)
        layout.addWidget(self.title)
        layout.addWidget(self.picture, 1)

    def set_image(self, path: Path) -> None:
        """Show a rendered chart inside the card, scaled to the card."""
        self._image = QPixmap(str(path))
        self._rescale()

    def _rescale(self) -> None:
        """Fit the stored picture to the current label size."""
        if getattr(self, "_image", None) is None or self._image.isNull():
            return
        size = self.picture.size()
        if size.width() < MIN_LAID_OUT_PX or size.height() < MIN_LAID_OUT_PX:
            # The card is not laid out yet; show the picture as it is so the
            # tile is never an empty rectangle (which is what Windows showed).
            self.picture.setPixmap(self._image)
            return
        self.picture.setPixmap(
            self._image.scaled(
                self.picture.size(),
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        )

    def resizeEvent(self, event: Any) -> None:  # noqa: N802 - Qt API
        """Rescale the picture after the card changes size."""
        super().resizeEvent(event)
        self._rescale()


class DesignerCanvas(QWidget):
    """The dashboard grid: twelve columns, tiles dropped onto it."""

    widget_added = Signal(object)
    widget_selected = Signal(object)

    def __init__(self, parent: Any = None) -> None:
        """An empty canvas that accepts chart drops."""
        super().__init__(parent)
        self.setAcceptDrops(True)
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self._layout = QGridLayout(self)
        self._layout.setSpacing(8)
        for column in range(CHART_COLUMNS):
            self._layout.setColumnStretch(column, 1)
        self._next_row = 0
        self._next_column = 0
        self.widgets: list[WidgetCard] = []
        self.selected: WidgetCard | None = None

    def add_widget(
        self,
        mark: MarkType,
        title: str | None = None,
        span: int = 4,
        *,
        row: int | None = None,
        column: int | None = None,
    ) -> WidgetCard:
        """Put one chart on the twelve-column grid and select it.

        A saved design names the cell each card sat in; without one the next
        free cell is used.
        """
        label = title or dict(MARKS).get(mark, mark.value)
        card = WidgetCard(mark, label, self)
        card.mousePressEvent = lambda _event, target=card: self.select(target)  # type: ignore[method-assign]
        span = max(1, min(span, CHART_COLUMNS))
        if row is not None and column is not None:
            self._next_row = max(self._next_row, row)
            self._next_column = max(0, min(column, CHART_COLUMNS - span))
        elif self._next_column + span > CHART_COLUMNS:
            self._next_column = 0
            self._next_row += 1
        self._layout.addWidget(card, self._next_row, self._next_column, 1, span)
        card.span = span
        card.row = self._next_row
        card.column = self._next_column
        self._next_column += span
        self.widgets.append(card)
        # Cards must never be squeezed below their own minimum, or they overlap.
        self.setMinimumHeight((self._next_row + 1) * CARD_ROW_HEIGHT + 12)
        self.select(card)
        self.widget_added.emit(card)
        return card

    def clear(self) -> None:
        """Take every card off the canvas and start the grid again."""
        for card in list(self.widgets):
            self._layout.removeWidget(card)
            card.setParent(None)
            card.deleteLater()
        self.widgets.clear()
        self.selected = None
        self._next_row = 0
        self._next_column = 0
        self.setMinimumHeight(CARD_ROW_HEIGHT + 12)

    def select(self, card: WidgetCard) -> None:
        """Mark one tile as the one being edited."""
        self.selected = card
        self.widget_selected.emit(card)

    def dragEnterEvent(self, event: Any) -> None:  # noqa: N802 - Qt API
        """Accept a chart dragged from the gallery."""
        if event.mimeData().hasFormat(MARK_MIME):
            event.acceptProposedAction()

    def dropEvent(self, event: Any) -> None:  # noqa: N802 - Qt API
        """Add the dropped chart at the drop point."""
        if not event.mimeData().hasFormat(MARK_MIME):
            return
        raw = bytes(event.mimeData().data(MARK_MIME)).decode()
        card = self.add_widget(MarkType(raw))
        card.move(event.position().toPoint() - QPoint(card.width() // 2, 0))
        event.acceptProposedAction()

    def column_span(self) -> int:
        """How many grid columns the canvas is divided into."""
        return CHART_COLUMNS

    def cell_of(self, card: WidgetCard) -> tuple[int, int, int, int]:
        """Where a card sits on the grid: row, column, row span, column span."""
        index = self._layout.indexOf(card)
        if index < 0:
            raise KeyError("card is not on this canvas")
        row, column, row_span, column_span = self._layout.getItemPosition(index)
        return row, column, row_span, column_span


_PREVIEW_ROOT: list[Path] = []


def _preview_folder() -> Path:
    """One preview folder for the process, reused.

    A fresh ``mkdtemp`` on every redraw leaks a directory per keystroke: a full
    suite run reached 65,211 entries in ``/tmp`` and the next call failed with
    "Too many links". The folder is made once and each editor keeps its own file
    name inside it.
    """
    if not _PREVIEW_ROOT or not _PREVIEW_ROOT[0].is_dir():
        _PREVIEW_ROOT[:] = [Path(tempfile.mkdtemp(prefix="omni-preview-"))]
    return _PREVIEW_ROOT[0]


class ChartEditor(QWidget):
    """Mark, field and aggregate, with a live preview drawn by the engine."""

    changed = Signal()

    def __init__(self, frame: pd.DataFrame, parent: Any = None) -> None:
        """Build the editor for one dataset."""
        super().__init__(parent)
        self._frame = frame
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.mark = QComboBox(self)
        for mark, label in MARKS:
            self.mark.addItem(label, mark.value)
        self.x_field = QComboBox(self)
        self.y_field = QComboBox(self)
        for column in frame.columns:
            self.x_field.addItem(str(column))
            self.y_field.addItem(str(column))
        # The vertical axis is the measure, so it opens on the first column that
        # holds numbers. It used to open on the second column whatever it held,
        # which killed the chart on any file whose second column is a name.
        numeric = first_numeric_column(frame)
        if numeric:
            self.y_field.setCurrentIndex(self.y_field.findText(numeric))
        else:
            self.y_field.setCurrentIndex(min(1, len(frame.columns) - 1))
        self.aggregate = QComboBox(self)
        for value, label in (("", "بدون"), ("sum", "مجموع"), ("mean", "متوسط"), ("count", "عدد")):
            self.aggregate.addItem(label, value)
        self.preview = QLabel(self)
        self.preview.setMinimumSize(380, 230)
        self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        # The cap notice is a label of its own, not a tooltip: a picture that
        # folded thirty thousand categories must say so where it is looked at.
        self.cap_notice = QLabel("", self)
        self.cap_notice.setObjectName("capNotice")
        self.cap_notice.setWordWrap(True)
        self.cap_notice.setVisible(False)
        rows = QHBoxLayout()
        for caption, widget in (
            ("الشكل", self.mark),
            ("المحور الأفقي", self.x_field),
            ("المحور الرأسي", self.y_field),
            ("التجميع", self.aggregate),
        ):
            rows.addWidget(QLabel(caption, self))
            rows.addWidget(widget)
        layout = QVBoxLayout(self)
        layout.addLayout(rows)
        layout.addWidget(self.preview, 1)
        layout.addWidget(self.cap_notice)
        self.mark.currentIndexChanged.connect(self.refresh)
        self.x_field.currentIndexChanged.connect(self.refresh)
        self.y_field.currentIndexChanged.connect(self.refresh)
        self.aggregate.currentIndexChanged.connect(self.refresh)
        self.last_path: Path | None = None
        self.refresh()

    def facet_fields(self) -> tuple[str, str] | None:
        """The two text columns small multiples split by, or None if there are not two.

        They are the first two text columns that are neither the horizontal axis
        nor the measure, in the file's own order.
        """
        taken = {self.x_field.currentText(), self.y_field.currentText()}
        names = [
            str(name)
            for name in self._frame.columns
            if str(name) not in taken and self._frame[name].dtype.kind not in "ifu"
        ]
        return (names[0], names[1]) if len(names) >= FACET_SIDES else None

    def facet_encoding(self) -> dict[Channel, FieldRef]:
        """The row and column channels for small multiples, empty if they cannot be had."""
        fields = self.facet_fields()
        if fields is None:
            return {}
        return {
            Channel.ROW: FieldRef(field=fields[0], dtype="text"),
            Channel.COLUMN: FieldRef(field=fields[1], dtype="text"),
        }

    def geo_field(self) -> str:
        """The first text column whose every value reads as 'latitude,longitude'.

        A map is drawn from real coordinates or not at all: there is no basemap and
        no guess at a country's position, so a column that does not parse as a pair
        of degrees is not a geo column.
        """
        for name in self._frame.columns:
            if self._frame[name].dtype.kind in "ifu":
                continue
            values = [str(value).replace(" ", "") for value in self._frame[name].tolist()]
            if not values:
                continue
            try:
                pairs = [value.split(",") for value in values]
                [float(pair[0]) for pair in pairs]
                [float(pair[1]) for pair in pairs]
            except (IndexError, ValueError):
                continue
            return str(name)
        return ""

    def flow_field(self) -> str:
        """The column that carries an edge as 'source→target', or empty.

        The renderer accepts a flow either as one column holding both ends or as a
        detail column plus a colour column naming the target. The editor has one
        category picker, so it takes the first form and refuses the second rather
        than naming a target column the reader never chose.
        """
        from omni.viz.marks_extra import EDGE_SEPARATOR  # noqa: PLC0415 - one constant, read once

        for name in self._frame.columns:
            if self._frame[name].dtype.kind in "ifu":
                continue
            values = [str(value) for value in self._frame[name].tolist()]
            if values and all(EDGE_SEPARATOR in value for value in values):
                return str(name)
        return ""

    def mark_encoding(self, mark: MarkType) -> dict[Channel, FieldRef]:
        """The channels a mark reads that the two-field editor does not fill itself.

        Each mark in the extra gallery states what it needs and nothing is guessed:
        a treemap labels by the chosen category, a sunburst reads its hierarchy
        path from it, a flow reads 'source→target' from a column that carries one, a
        map reads a coordinate column, and a calendar heatmap colours by the
        measure. When the frame cannot supply it the mark gets no channel, and the
        card says why instead of drawing another shape.
        """
        if mark is MarkType.SMALL_MULTIPLES:
            return self.facet_encoding()
        category = self.x_field.currentText()
        measure = self.y_field.currentText()
        texts = [
            str(name) for name in self._frame.columns if self._frame[name].dtype.kind not in "ifu"
        ]
        if mark in (MarkType.TREEMAP, MarkType.SUNBURST):
            field = category if category in texts else (texts[0] if texts else "")
            return {Channel.COLOR: FieldRef(field=field, dtype="text")} if field else {}
        if mark in (MarkType.SANKEY, MarkType.NETWORK):
            field = self.flow_field() or (category if category in texts else "")
            return {Channel.DETAIL: FieldRef(field=field, dtype="text")} if field else {}
        if mark is MarkType.MAP:
            field = self.geo_field()
            return {Channel.GEO: FieldRef(field=field, dtype="text")} if field else {}
        if mark is MarkType.CALENDAR_HEATMAP:
            return {Channel.COLOR: FieldRef(field=measure, dtype="money")} if measure else {}
        return {}

    def spec(self) -> Any:
        """The chart spec the editor currently describes."""
        aggregate = self.aggregate.currentData()
        mark = MarkType(self.mark.currentData())
        x_name = self.x_field.currentText()
        y_name = self.y_field.currentText()
        contract = DatasetContract(
            "dataset:designer",
            "0" * 64,
            tuple(str(column) for column in self._frame.columns),
            len(self._frame),
        )
        return _spec(
            contract,
            chart_id="designer-preview",
            title_ar=f"{y_name} حسب {x_name}",
            title_en="designer preview",
            mark=mark,
            encoding={
                Channel.X: FieldRef(field=x_name, dtype="text"),
                Channel.Y: FieldRef(
                    field=y_name,
                    dtype="money",
                    aggregate=Aggregate(aggregate) if aggregate else None,
                ),
                **(self.mark_encoding(mark)),
            },
            x_title=(x_name, x_name),
            y_title=(y_name, y_name),
            theme=Theme(),
            aggregated=bool(aggregate),
            labels=[f"{aggregate}({y_name})"] if aggregate else None,
        )

    def refresh(self) -> QPixmap | None:
        """Draw the current spec and show it."""
        target = _preview_folder() / f"preview-{id(self)}.png"
        try:
            result = render(self.spec(), self._frame.to_dict(orient="records"), target)
        except Exception:  # the editor reports in Arabic, never prints an exception
            # An exception's text is English and names Python types; the reader
            # gets a sentence and a way forward instead.
            self.preview.setText("مش قادرين نرسم الاختيار ده. جرّب عمود أرقام على المحور الرأسي.")
            self.last_path = None
            self.changed.emit()
            return None
        self.last_path = result.path
        cap = result.aggregation
        if cap.applied:
            self.cap_notice.setText(
                t(
                    "viz.cap.notice",
                    hidden=f"{cap.hidden:,}",
                    total=f"{cap.total_value:,.2f}",
                    categories=f"{cap.total_categories:,}",
                    limit=f"{cap.limit:,}",
                )
            )
            self.cap_notice.setVisible(True)
        else:
            self.cap_notice.clear()
            self.cap_notice.setVisible(False)
        self.preview.setPixmap(
            QPixmap(str(result.path)).scaled(
                self.preview.size(),
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        )
        self.changed.emit()
        return self.preview.pixmap()


class FilterPanel(QWidget):
    """Filters and parameters that narrow what the canvas shows."""

    changed = Signal()

    def __init__(self, frame: pd.DataFrame, parent: Any = None) -> None:
        """Build the filter list for one dataset."""
        super().__init__(parent)
        self._frame = frame
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.field = QComboBox(self)
        self.field.addItems([str(column) for column in frame.columns])
        self.low = QLineEdit(self)
        self.low.setPlaceholderText("من")
        self.high = QLineEdit(self)
        self.high.setPlaceholderText("إلى")
        self.add_button = QPushButton("إضافة فلتر", self)
        self.add_button.clicked.connect(self.add_filter)
        self.listing = QListWidget(self)
        self.filters: list[tuple[str, float | None, float | None]] = []
        self.parameter_table = QTableWidget(0, 2, self)
        self.parameter_table.setHorizontalHeaderLabels(["البارامتر", "القيمة"])
        self.parameter_table.setMinimumHeight(96)
        self.add_parameter_button = QPushButton("إضافة بارامتر", self)
        self.add_parameter_button.clicked.connect(self.add_parameter)
        row = QHBoxLayout()
        row.addWidget(self.field)
        row.addWidget(self.low)
        row.addWidget(self.high)
        row.addWidget(self.add_button)
        parameters_row = QHBoxLayout()
        parameters_row.addWidget(self.add_parameter_button)
        parameters_row.addStretch(1)
        layout = QVBoxLayout(self)
        layout.addLayout(row)
        layout.addWidget(self.listing)
        layout.addLayout(parameters_row)
        layout.addWidget(self.parameter_table)

    def add_parameter(self) -> None:
        """Add one named numeric parameter with an empty value."""
        row = self.parameter_table.rowCount()
        self.parameter_table.insertRow(row)
        self.parameter_table.setItem(row, 0, QTableWidgetItem(PARAMETER_MIN))
        self.parameter_table.setItem(row, 1, QTableWidgetItem(""))

    def parameters(self) -> dict[str, float]:
        """The parameters that carry a usable number."""
        found: dict[str, float] = {}
        for row in range(self.parameter_table.rowCount()):
            name = self.parameter_table.item(row, 0)
            value = self.parameter_table.item(row, 1)
            if name is None or value is None:
                continue
            label = name.text().strip()
            text = value.text().strip()
            if not label or not text:
                continue
            try:
                found[label] = float(text)
            except ValueError:
                continue
        return found

    def apply_parameters(self, frame: pd.DataFrame, value_column: str) -> pd.DataFrame:
        """Keep only the rows inside the bounds the parameters set."""
        params = self.parameters()
        low = params.get(PARAMETER_MIN)
        high = params.get(PARAMETER_MAX)
        kept = frame
        if low is not None and value_column in kept.columns:
            kept = kept[kept[value_column] >= low]
        if high is not None and value_column in kept.columns:
            kept = kept[kept[value_column] <= high]
        return kept

    def add_filter(self) -> None:
        """Add the typed range as a filter and list it."""
        low = float(self.low.text()) if self.low.text().strip() else None
        high = float(self.high.text()) if self.high.text().strip() else None
        name = self.field.currentText()
        if low is None and high is None:
            return
        self.filters.append((name, low, high))
        low_text = low if low is not None else "—"
        high_text = high if high is not None else "—"
        self.listing.addItem(f"{name}: {low_text} … {high_text}")
        self.changed.emit()

    def apply(self, frame: pd.DataFrame) -> pd.DataFrame:
        """The rows the filters keep."""
        kept = frame
        for name, low, high in self.filters:
            if low is not None:
                kept = kept[kept[name] >= low]
            if high is not None:
                kept = kept[kept[name] <= high]
        return kept

    def rows_left(self) -> int:
        """How many rows survive the filters."""
        return len(self.apply(self._frame))


class DesignerPanel(QWidget):
    """Gallery, canvas, editor and filters in one designer."""

    source_highlighted = Signal(str, object)

    def __init__(self, frame: pd.DataFrame, parent: Any = None) -> None:  # noqa: PLR0915
        """Wire the four parts together."""
        super().__init__(parent)
        self._frame = numeric_frame(frame)
        self._value_column = first_numeric_column(self._frame) or str(frame.columns[1])
        self.design_path = Path(tempfile.gettempdir()) / "omni-design.json"
        self.status_message = ""
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.gallery = ChartGallery(self)
        self.gallery.setMaximumHeight(112)
        self.canvas = DesignerCanvas(self)
        self.editor = ChartEditor(frame, self)
        self.filters = FilterPanel(frame, self)
        left = QVBoxLayout()
        left.addWidget(QLabel("معرض الرسوم", self))
        left.addWidget(self.gallery)
        left.addWidget(QLabel("لوحة المتابعة", self))
        left.addWidget(self.canvas, 1)
        self._connection = duckdb.connect()
        self._connection.register("designer", frame)
        self.inspector = SourceInspector(
            self._connection,
            "designer",
            value_field=str(frame.columns[1]),
            category_field=str(frame.columns[0]),
            parent=self,
        )
        self.jobs = TaskRunner(self)
        self.progress = QProgressBar(self)
        self.progress.setRange(0, 100)
        self.cancel_button = QPushButton("تحديث في الخلفية", self)
        self.cancel_button.clicked.connect(self.start_background_refresh)
        self.abort_button = QPushButton("إلغاء", self)
        self.abort_button.clicked.connect(self.jobs.cancel)
        self.abort_button.setEnabled(False)
        self.save_button = QPushButton("حفظ التصميم", self)
        self.save_button.clicked.connect(lambda: self.save_design(self.design_path))
        self.load_button = QPushButton("تحميل التصميم", self)
        self.load_button.clicked.connect(lambda: self.load_design(self.design_path))
        bottom = QHBoxLayout()
        bottom.addWidget(self.save_button)
        bottom.addWidget(self.load_button)
        bottom.addWidget(self.cancel_button)
        bottom.addWidget(self.abort_button)
        bottom.addWidget(self.progress, 1)
        right = QVBoxLayout()
        right.addWidget(self.editor, 0)
        right.addWidget(QLabel("الفلاتر والبارامترات", self))
        right.addWidget(self.filters, 0)
        right.addWidget(self.inspector, 1)
        column = QHBoxLayout()
        column.addLayout(left, 3)
        column.addLayout(right, 2)
        column.addLayout(bottom, 0)
        self.setLayout(column)
        self.jobs.started.connect(lambda: self.abort_button.setEnabled(True))
        self.jobs.progress.connect(self.progress.setValue)
        self.jobs.finished.connect(self._job_finished)
        self.jobs.cancelled.connect(self._job_cancelled)
        self.jobs.failed.connect(self._job_failed)
        self.canvas.widget_added.connect(self._draw_card)
        self.canvas.widget_selected.connect(self._load_card)
        self.editor.changed.connect(self._redraw_selected)
        self.filters.changed.connect(self._redraw_all)

    def start_background_refresh(self) -> bool:
        """Repaint every card on a worker thread, cancellably."""
        if self.jobs.is_running():
            return False

        def work(report: Any, should_cancel: Any) -> int:
            cards = list(self.canvas.widgets)
            for index, card in enumerate(cards, start=1):
                if should_cancel():
                    raise JobCancelledError
                self._paint(card)
                report(int(index / max(len(cards), 1) * 100))
            return len(cards)

        return bool(self.jobs.start(work))

    def _job_finished(self, value: Any) -> None:
        """Say what the background pass did."""
        self.abort_button.setEnabled(False)
        self.progress.setValue(100)
        self.status_message = f"أُعيد رسم {value} بطاقة"

    def _job_cancelled(self) -> None:
        """Say the background pass stopped early."""
        self.abort_button.setEnabled(False)
        self.status_message = "أُلغي التحديث"

    def _job_failed(self, message: str) -> None:
        """Say the background pass failed."""
        self.abort_button.setEnabled(False)
        self.status_message = f"فشل التحديث: {message}"

    def _rows(self) -> list[dict[str, Any]]:
        """The rows the filters and parameters leave, as the renderer wants them."""
        kept = self.filters.apply_parameters(self._frame, self._value_column)
        return self.filters.apply(kept).to_dict(orient="records")

    def design(self) -> dict[str, Any]:
        """Everything a saved design has to carry to come back the same."""
        return {
            "version": DESIGN_VERSION,
            "cards": [
                {
                    "mark": card.mark.value,
                    "title": card.title.text(),
                    "span": card.span,
                    "row": card.row,
                    "column": card.column,
                }
                for card in self.canvas.widgets
            ],
            "filters": [
                {"field": name, "low": low, "high": high}
                for name, low, high in self.filters.filters
            ],
            "parameters": self.filters.parameters(),
        }

    def save_design(self, path: str | Path) -> Path:
        """Write the design as canonical JSON and say where it went."""
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(
            json.dumps(self.design(), ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        self.status_message = f"حُفظ التصميم: {target.name}"
        return target

    def load_design(self, path: str | Path) -> int:
        """Replace the canvas with the design stored in ``path``."""
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
        if payload.get("version") != DESIGN_VERSION:
            raise ValueError(f"نسخة تصميم غير مدعومة: {payload.get('version')!r}")
        self.canvas.clear()
        for card in payload.get("cards", []):
            self.canvas.add_widget(
                MarkType(card["mark"]),
                str(card.get("title", "")),
                span=int(card.get("span", 4)),
                row=int(card.get("row", 0)),
                column=int(card.get("column", 0)),
            )
        self.filters.filters = [
            (str(item["field"]), item.get("low"), item.get("high"))
            for item in payload.get("filters", [])
        ]
        self.filters.listing.clear()
        for name, low, high in self.filters.filters:
            low_text = low if low is not None else "—"
            high_text = high if high is not None else "—"
            self.filters.listing.addItem(f"{name}: {low_text} … {high_text}")
        self.filters.parameter_table.setRowCount(0)
        for name, value in sorted(payload.get("parameters", {}).items()):
            row = self.filters.parameter_table.rowCount()
            self.filters.parameter_table.insertRow(row)
            self.filters.parameter_table.setItem(row, 0, QTableWidgetItem(str(name)))
            self.filters.parameter_table.setItem(row, 1, QTableWidgetItem(str(value)))
        self.status_message = f"حُمّل التصميم: {Path(path).name}"
        return len(self.canvas.widgets)

    def highlight_source(self, value: str) -> tuple[Path, tuple[float, float, float, float]] | None:
        """Render the selected card and point at one category's box."""
        card = self.canvas.selected
        if card is None:
            return None
        target = Path(tempfile.mkdtemp(prefix="omni-highlight-")) / "highlight.png"
        spec = self.editor.spec().model_copy(update={"mark": card.mark})
        result = render(spec, self._rows(), target)
        for label, box in result.boxes:
            if label == value:
                self.source_highlighted.emit(str(result.path), box)
                return result.path, box
        return None

    def _draw_card(self, card: WidgetCard) -> None:
        """Point the editor at what the dropped mark reads, then paint it."""
        self._fit_editor_to(card)
        self._paint(card)

    def _fit_editor_to(self, card: WidgetCard) -> None:
        """Move the editor's X to the column the dropped mark reads, when it must.

        A calendar heatmap is the one mark whose X comes from the editor: dates
        along the top, the measure as the colour. Dropped on a fresh editor, X was
        the first column whatever it held, so the first paint refused the frame
        with a warning and the card drew a bar chart until the reader changed the
        field. The signals are blocked for the same reason as in ``_base_spec``:
        a field change asks for a repaint, and this runs inside one.
        """
        if card.mark is not MarkType.CALENDAR_HEATMAP:
            return
        if self.editor.x_field.currentText() in date_columns(self._frame):
            return
        column = first_date_column(self._frame)
        if not column:
            return
        was_blocked = self.editor.x_field.blockSignals(True)
        try:
            self.editor.x_field.setCurrentText(column)
        finally:
            self.editor.x_field.blockSignals(was_blocked)

    def _paint(self, card: WidgetCard) -> None:
        """Render one card, and never let a raw error reach the user.

        The first Windows build put a pydantic validation dump in the card and a
        "could not convert string to float" under it, because the editor's spec
        was drawn against a label column. The editor's spec is tried first; if the
        frame cannot satisfy it, a plain bar chart of the frame's own numeric
        column is drawn instead, and only when even that fails does the card say
        one Arabic line.
        """
        target = Path(tempfile.mkdtemp(prefix="omni-card-")) / "card.png"
        base = self._base_spec()
        if base is None:
            card.picture.setText(CARD_FAILED_TEXT)
            self.status_message = CARD_FAILED_TEXT
            return
        spec = base.model_copy(update={"mark": card.mark})
        extra = self.editor.mark_encoding(card.mark)
        if extra:
            spec = spec.model_copy(update={"encoding": {**spec.encoding, **extra}})
        reason = CARD_FAILED_TEXT
        fallback = self._fallback_spec(base)
        for candidate, is_fallback in ((spec, False), (fallback, True)):
            if candidate is None:
                continue
            try:
                result = render(candidate, self._rows(), target)
            except RenderError as error:
                # Our own renderer's message is written for the reader; a
                # validation dump or a conversion error never is.
                _LOGGER.warning("card %s could not draw: %s", card.title.text(), error)
                reason = str(error) or CARD_FAILED_TEXT
                continue
            except Exception as error:
                _LOGGER.warning("card %s could not draw: %s", card.title.text(), error)
                continue
            card.set_image(result.path)
            # A card that drew another shape says so on hover: the reader asked
            # for a heatmap and got bars, and a silent swap is its own surprise.
            card.picture.setToolTip(t("shell.designer.fallback_note") if is_fallback else "")
            return
        card.picture.setText(reason)
        self.status_message = reason

    def _base_spec(self) -> ChartSpec | None:
        """The editor's spec, or its bar-chart version when the mark cannot be built.

        A heatmap needs a colour channel the editor may not have, and building the
        spec then raises before any drawing starts; that is what left a tile empty
        in the first Windows build.
        """
        try:
            return self.editor.spec()
        except Exception as error:
            _LOGGER.warning("editor spec could not be built: %s", error)
        index = self.editor.mark.findData(MarkType.BAR.value)
        if index < 0:
            return None
        current = self.editor.mark.currentIndex()
        # Switching the mark here is a read, not a user edit. Without the block
        # the combo's change signal asks for a refresh, the refresh repaints the
        # selected card, and the repaint asks for this spec again: a loop that
        # never ends and left the design tab hung.
        was_blocked = self.editor.mark.blockSignals(True)
        try:
            self.editor.mark.setCurrentIndex(index)
            return self.editor.spec()
        except Exception as error:
            _LOGGER.warning("bar spec could not be built: %s", error)
            return None
        finally:
            self.editor.mark.setCurrentIndex(current)
            self.editor.mark.blockSignals(was_blocked)

    def _fallback_spec(self, base: ChartSpec) -> ChartSpec | None:
        """A bar chart of the frame's first numeric column, or None if it has none."""
        numbers = [
            str(name) for name in self._frame.columns if self._frame[name].dtype.kind in "ifu"
        ]
        if not numbers:
            return None
        labels = [str(name) for name in self._frame.columns if str(name) not in numbers]
        encoding = {
            Channel.X: FieldRef(
                field=(labels or numbers)[0], dtype="string" if labels else "number"
            ),
            Channel.Y: FieldRef(field=numbers[0], dtype="number"),
        }
        return base.model_copy(
            update={
                "mark": MarkType.BAR,
                "encoding": encoding,
                "axes": [],
                "data": base.data.model_copy(
                    update={"columns": [str(name) for name in self._frame.columns]}
                ),
            }
        )

    def _load_card(self, card: WidgetCard) -> None:
        """Point the editor at the selected card: its mark, and the fields it reads.

        Switching the mark asks for a repaint, and on a fresh editor that repaint
        ran before the fields were fitted: a dropped calendar heatmap painted once
        against the first column, logged a warning, and drew a bar chart until the
        reader changed the field. The signals stay blocked here and ``_draw_card``
        does the one repaint that matters.
        """
        index = self.editor.mark.findData(card.mark.value)
        if index < 0:
            return
        was_blocked = self.editor.mark.blockSignals(True)
        try:
            self.editor.mark.setCurrentIndex(index)
        finally:
            self.editor.mark.blockSignals(was_blocked)
        self._fit_editor_to(card)
        # الإشارات كانت مقفولة، فمعاينة المحرر كانت بتفضل على الرسم اللي اترسم
        # وقت بناء اللوحة (مارك تاني خالص) لحد أول تعديل. الرسمة الواحدة دي هي
        # اللي بتخلي المعاينة تقول نفس اللي الكارت بيقوله.
        self.editor.refresh()

    def _redraw_selected(self) -> None:
        """Repaint the selected card after an edit."""
        if self.canvas.selected is not None:
            self._paint(self.canvas.selected)

    def _redraw_all(self) -> None:
        """Repaint every card after a filter change."""
        for card in self.canvas.widgets:
            self._paint(card)
