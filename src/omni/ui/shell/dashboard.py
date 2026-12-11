"""A live dashboard over the open table: filters, KPI cards and a chart you can press.

The design asks for a dashboard whose numbers and picture come from one query, so
a bar and a card can never disagree. Every figure here is read from the table's
own DuckDB connection with the active filters in the WHERE clause, and the bars
are drawn by this widget rather than pasted in as an image, because a bar the
reader can press has to know where it is.

A press on a bar adds a filter, and every other part of the screen narrows with
it. The chips above the chart say what is narrowing and take it back.
"""

# ruff: noqa: S608 - every identifier passes through _ident(); values are bound.

from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Any

from PySide6.QtCore import QPoint, QRect, QSize, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QFontMetrics,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QPalette,
    QPen,
    QPixmap,
)
from PySide6.QtSvg import QSvgGenerator
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from omni.branding.catalog import t
from omni.dataset.temporal import is_temporal_column
from omni.format.numbers import number_text as _unified
from omni.ui import b_theme
from omni.ui.components.cards import Card
from omni.ui.components.fields import Switch
from omni.ui.scratch import scratch_folder, scratch_number
from omni.ui.shell.b_shell import KpiCard
from omni.viz.axis import axis_ticks
from omni.viz.dashboard import Bookmark

__all__ = ["BarChart", "DashboardScreen"]

#: القوالب الستة اللي الكتالوج بيسمّيها: كل واحد تجميع جاهز على البيانات المفتوحة.
_TEMPLATES: tuple[tuple[str, str, str], ...] = (
    ("audit", "shell.dashboard.template_audit", "sum"),
    ("tax", "shell.dashboard.template_tax", "sum"),
    ("statements", "shell.dashboard.template_statements", "sum"),
    ("kpi", "shell.dashboard.template_kpi", "count"),
    ("spc", "shell.dashboard.template_spc", "avg"),
    ("eda", "shell.dashboard.template_eda", "avg"),
)

#: المارك اللي كل قالب في الكتالوج بيرسمه. القوالب مش أعمدة بس: كل واحد
#: بيسمّي مارك من ماركات المحرك الـ28، والكارت بيرسمه بـ`viz.render`، فاختيار
#: القالب معناه اختيار شكل الرسم مش تجميع بس.
_TEMPLATE_MARKS: dict[str, str] = {
    "audit": "bar",
    "tax": "column",
    "statements": "line",
    "kpi": "bar",
    "spc": "control_chart",
    "eda": "area",
}


def template_marks() -> dict[str, str]:
    """مارك كل قالب في الكتالوج، بمفتاح القالب نفسه اللي في `_TEMPLATES`."""
    return dict(_TEMPLATE_MARKS)


#: How many categories a bar chart shows before the rest are folded into «أخرى».
#: تاريخ ISO كنص: `2026-01-05` أو `2026-01-05 10:30` أو `2026-01-05T10:30`.
_ISO_DATE = re.compile(r"\d{4}-\d{2}-\d{2}(?:[ T]\d{2}:\d{2}(?::\d{2})?)?")

MAX_BARS = 12


#: عرض لوحة الخصائص: ٣٠٠ بكسل من الكتالوج، وبتزحزح المحتوى مش بتطفّي عليه.
PANEL_WIDTH = 300


#: The grip a selected element carries in edit mode, and the narrowest a card may
#: be dragged to: below that its own title and value stop fitting.
HANDLE_SIZE = 12
MIN_ELEMENT_WIDTH = 160


#: طول بصمة sha256 بالحروف، والمسموح منها: العقد بيطلب 64 خانة سداسية عشرية.
_SHA256_HEX_LENGTH = 64
_HEX_DIGITS = "0123456789abcdef"


class ResizeHandle(QWidget):
    """The grip on a selected element: dragging it asks for a new width."""

    dragged = Signal(int)

    def __init__(self, target: QWidget, parent: Any = None) -> None:
        """Build a grip that measures the element it resizes, not the screen it sits on."""
        super().__init__(parent if parent is not None else target)
        self.target = target
        self.setObjectName("dashResizeHandle")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFixedSize(HANDLE_SIZE, HANDLE_SIZE)
        self.setCursor(Qt.CursorShape.SizeHorCursor)
        self.setToolTip(t("shell.dashboard.resize_handle"))
        self._mode = "light"
        self._start_x = 0
        self._start_width = 0

    def set_theme(self, mode: str) -> None:
        """Paint the grip in the window's mode, from that mode's own tokens."""
        self._mode = mode
        self.update()

    def paintEvent(self, _event: QPaintEvent) -> None:  # noqa: N802 - Qt API
        """Draw the grip itself, in the theme's own ink.

        The grip is painted rather than styled: a plain QWidget carries no sheet of
        its own, and the one control that says "this element can be resized" has to
        be visible whatever sheet the window is wearing.
        """
        # اللون من لوحة الثيم الحالية، مش رقم مكتوب في الكود: الجريب بيتلوّن زي
        # أي عنصر تاني في النافذة، في الفاتح والداكن، ومفيش لون احتياطي بيسكّت.
        palette = b_theme.palette(b_theme.current_mode())
        ink = palette.color(QPalette.ColorRole.Highlight)
        surface = palette.color(QPalette.ColorRole.Window)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setPen(QPen(ink, 1))
        painter.setBrush(surface)
        painter.drawRoundedRect(self.rect().adjusted(0, 0, -1, -1), 2, 2)
        for offset in (3, 6, 9):
            painter.drawLine(offset, HANDLE_SIZE - 3, HANDLE_SIZE - 3, offset)
        painter.end()

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802 - Qt API
        """Remember where the drag started and how wide the element was."""
        self._start_x = int(event.globalPosition().x())
        self._start_width = self.target.width()
        event.accept()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802 - Qt API
        """Ask for the width the pointer is at, not for a step."""
        if event.buttons() & Qt.MouseButton.LeftButton:
            self.dragged.emit(self._start_width + int(event.globalPosition().x()) - self._start_x)
            event.accept()
            return
        super().mouseMoveEvent(event)


def _ltr_number(text: str) -> str:
    """A number drawn in an Arabic window: the minus stays on its left.

    Qt lays text out in the widget's direction, so ``-20,000`` came out as
    ``20,000-`` — the sign at the far end, which a reader sees as a positive
    number with a dash after it. A left-to-right mark makes the number run the
    way it is written.
    """
    return f"\u200e{text}"


def _value_y(value: float, *, low: float, high: float, top: int, base: int) -> int:
    """Where a value sits in the plot box: the axis spans `low`…`high`.

    The bottom of the box is `base` and the top is `top`. Zero is somewhere
    inside the box when the series has a loss, so the geometry is one line the
    bars, the gridlines and the zero line all share.
    """
    span = high - low
    if span == 0:
        return base
    return round(base - (base - top) * ((value - low) / span))


class BarChart(QWidget):
    """Bars drawn from a series, each one pressable."""

    bar_clicked = Signal(int)

    def __init__(self, parent: Any = None) -> None:
        """An empty chart that paints its own axes and bars."""
        super().__init__(parent)
        self.setObjectName("barChart")
        self.setMinimumHeight(240)
        self.setMouseTracking(True)
        self._series: list[tuple[str, float]] = []
        self._hover = -1
        self._highlight = ""
        self._mode = "light"

    def set_highlight(self, label: str) -> int:
        """العمود المختار: هو الوحيد اللي بيفضل بلون التمييز."""
        self._highlight = label or ""
        self.update()
        return 0

    def set_series(self, series: list[tuple[str, float]]) -> int:
        """Replace the bars, and hand back how many were drawn."""
        self._series = [(str(label), float(value)) for label, value in series]
        self._hover = -1
        self.update()
        return len(self._series)

    def series(self) -> list[tuple[str, float]]:
        """The bars as they stand."""
        return list(self._series)

    def set_theme(self, mode: str) -> None:
        """Repaint in the mode the window is in."""
        self._mode = mode
        self.update()

    def _slot(self) -> float:
        """The width one bar owns inside the plot box."""
        left, _top, right, _base = self._plot()
        return (right - left) / max(len(self._series), 1)

    def _pad(self) -> int:
        """Room for the axis labels on the reading side."""
        return 56

    def _axis_width(self) -> int:
        """The strip the value labels take on the reading side of the plot."""
        return 56

    def grid_values(self) -> list[float]:
        """The value axis: round ticks from the lowest loss (or zero) to the top."""
        if not self._series:
            return []
        return axis_ticks([value for _label, value in self._series])

    def value_text(self, index: int) -> str:
        """What one bar says above itself."""
        if not 0 <= index < len(self._series):
            return ""
        return _number_text(self._series[index][1])

    def _slot_left(self, index: int) -> int:
        """The left edge of one slot, measured from the reading edge."""
        left, _top, right, _base = self._plot()
        slot = self._slot()
        if self.layoutDirection() == Qt.LayoutDirection.RightToLeft:
            # Arabic reads from the right, so the biggest bar is the first on the right.
            return int(right - (index + 1) * slot)
        return int(left + index * slot)

    def bar_rect(self, index: int) -> QRect:
        """Where one bar is drawn, so a press or a test can point at it."""
        slot = self._slot()
        left = self._slot_left(index)
        return QRect(int(left + slot * 0.15), 0, int(slot * 0.7), self.height())

    def _paint_value_axis(
        self,
        painter: QPainter,
        tokens: dict[str, str],
        values: list[float],
        *,
        low: float,
        high: float,
        zero_y: int,
    ) -> None:
        """خطوط الشبكة وأرقامها، وخط الصفر لما السلسلة فيها خسارة.

        الأرقام والخطوط بيتحسبوا من نفس ``_value_y`` اللي الأعمدة بتستخدمه،
        فعلامة المحور وطول العمود ما يقدروش يختلفوا.
        """
        left, top, right, base = self._plot()
        grid_pen = QPen(QColor(tokens["border_subtle"]))
        grid_pen.setStyle(Qt.PenStyle.DashLine)
        for step_value in values:
            y = _value_y(step_value, low=low, high=high, top=top, base=base)
            painter.setPen(grid_pen)
            painter.drawLine(left, y, right, y)
            painter.setPen(QPen(QColor(tokens["text_faint"])))
            text = _ltr_number(_number_text(step_value))
            if self.layoutDirection() == Qt.LayoutDirection.RightToLeft:
                painter.drawText(
                    right + 4,
                    y - 8,
                    self.width() - right - 6,
                    16,
                    int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
                    text,
                )
            else:
                painter.drawText(
                    2,
                    y - 8,
                    left - 6,
                    16,
                    int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter),
                    text,
                )
        if low < 0:
            # خط الصفر: العمود السالب بيتقاس منه لتحت، والقارئ لازم يشوفه.
            painter.setPen(QPen(QColor(tokens["border_default"])))
            painter.drawLine(left, zero_y, right, zero_y)

    def bar_at(self, point: QPoint) -> int | None:
        """Which bar a point lands on, or nothing outside the plot."""
        if not self._series:
            return None
        left, top, right, base = self._plot()
        if not (top <= point.y() <= base):
            return None
        x = point.x()
        if self.layoutDirection() == Qt.LayoutDirection.RightToLeft:
            if not (left <= x <= right):
                return None
            index = int((right - x) / self._slot())
        else:
            if not (left <= x <= right):
                return None
            index = int((x - left) / self._slot())
        if 0 <= index < len(self._series):
            return index
        return None

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802 - Qt API
        """A press on a bar reports which one."""
        index = self.bar_at(event.position().toPoint())
        if index is not None:
            self.bar_clicked.emit(index)
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802 - Qt API
        """Track the bar under the pointer, so it can lift on hover."""
        hover = self.bar_at(event.position().toPoint())
        if hover != self._hover:
            self._hover = -1 if hover is None else hover
            self.update()
        super().mouseMoveEvent(event)

    def _plot(self) -> tuple[int, int, int, int]:
        """The plot box: left, top, right, base."""
        axis = self._axis_width()
        if self.layoutDirection() == Qt.LayoutDirection.RightToLeft:
            # Arabic reads from the right, so the numbers sit on the right edge.
            return 12, 22, self.width() - axis, self.height() - 34
        return axis, 22, self.width() - 12, self.height() - 34

    def paintEvent(self, _event: QPaintEvent) -> None:  # noqa: N802 - Qt API
        """Draw the bars, their labels and the value of the tallest one."""
        painter = QPainter(self)
        # Straight gridlines have to land on a whole pixel, so shapes are drawn
        # without smoothing and only the text is smoothed.
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        tokens = b_theme.tokens()["color"][self._mode]
        painter.fillRect(self.rect(), QColor(tokens["bg_surface"]))
        if not self._series:
            painter.setPen(QPen(QColor(tokens["text_faint"])))
            painter.drawText(
                self.rect(), Qt.AlignmentFlag.AlignCenter, t("shell.dashboard.no_data")
            )
            painter.end()
            return
        left, top, right, base = self._plot()
        values = self.grid_values()
        # المحور بيمتد من أوطى قيمة (أو الصفر) لأعلى قيمة، مش من الصفر لأعلى
        # بس: سلسلة خسائر كان محورها ٠…١ والعمود بيتحسب value/ceiling فبيطلع
        # بارتفاع سالب، يعني مستطيل بيتعلّق تحت الخط بقيمة مالهاش معنى.
        low = values[0] if values else 0.0
        high = values[-1] if values else 1.0
        slot = (right - left) / max(len(self._series), 1)
        metrics = QFontMetrics(self.font())
        zero_y = _value_y(0.0, low=low, high=high, top=top, base=base)
        self._paint_value_axis(painter, tokens, values, low=low, high=high, zero_y=zero_y)
        for index, (label, value) in enumerate(self._series):
            bar_left = int(self._slot_left(index) + slot * 0.15)
            width = int(slot * 0.7)
            value_y = _value_y(value, low=low, high=high, top=top, base=base)
            bar_top = min(zero_y, value_y)
            height = abs(zero_y - value_y)
            # سلسلة واحدة = لون واحد. ألوان مختلفة لكل عمود بتتقري كإن كل عمود
            # فئة معناها مختلف، والفرق بين رسم احترافي ورسم تقرير مدرسي هو ده
            # بالظبط. العمود اللي القارئ اختاره بس هو اللي بياخد لون التمييز.
            colour = QColor(tokens.get("chart_1", tokens["accent_primary"]))
            if self._highlight and label != self._highlight:
                muted = QColor(colour)
                muted.setAlphaF(0.35)
                colour = muted
            if index == self._hover:
                colour = colour.lighter(112)
            painter.fillRect(bar_left, bar_top, width, height, colour)
            # Every bar carries its own number, not only the tallest. A loss
            # carries it under the bar, away from the zero line.
            label_top = bar_top - 18 if value >= 0 else bar_top + height + 2
            painter.setPen(QPen(QColor(tokens["text_primary"])))
            painter.drawText(
                bar_left - int(slot * 0.1),
                label_top,
                int(slot * 0.9),
                16,
                int(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter),
                _ltr_number(self.value_text(index)),
            )
            painter.setPen(QPen(QColor(tokens["text_secondary"])))
            text = metrics.elidedText(label, Qt.TextElideMode.ElideRight, int(slot))
            painter.drawText(
                self._slot_left(index),
                base + 6,
                int(slot),
                18,
                int(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop),
                text,
            )
        painter.setPen(QPen(QColor(tokens["border_default"])))
        painter.drawLine(left, base, right, base)
        painter.end()


#: A picture narrower or shorter than this has no size to scale to yet.
MIN_PICTURE_SIDE = 2


class DashboardScreen(QWidget):
    """The dashboard: settings on the reading edge, cards and a chart beside them."""

    MIN_ELEMENT_WIDTH = MIN_ELEMENT_WIDTH

    def __init__(  # noqa: PLR0915 - one screen, built once
        self, model: Any = None, theme_name: str = "light", parent: Any = None
    ) -> None:
        """Build the screen empty; ``set_model`` fills it from a table."""
        super().__init__(parent)
        self.setObjectName("dashboardScreen")
        self._model: Any = None
        self._theme = theme_name
        self._filters: dict[str, str] = {}
        self._dimension = ""
        self._measure = ""
        self._aggregation = "sum"
        self._edit = False
        self._views: dict[str, dict[str, Any]] = {}
        self._handles: dict[QFrame, ResizeHandle] = {}
        self._selected: QWidget | None = None
        self.element_frames: list[QFrame] = []
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(8)

        header = QHBoxLayout()
        self.title = QLabel(t("shell.ribbon.dashboard"), self)
        self.title.setObjectName("screenTitle")
        header.addWidget(self.title)
        header.addStretch(1)
        self.dimension_box = QComboBox(self)
        self.dimension_box.setObjectName("dashDimension")
        self.measure_box = QComboBox(self)
        self.measure_box.setObjectName("dashMeasure")
        self.aggregation_box = QComboBox(self)
        self.aggregation_box.setObjectName("dashAggregation")
        for label, key in (
            (t("shell.dashboard.sum"), "sum"),
            (t("shell.dashboard.avg"), "avg"),
            (t("shell.dashboard.count"), "count"),
        ):
            self.aggregation_box.addItem(label, key)
        for widget, caption in (
            (self.dimension_box, t("shell.dashboard.group_by")),
            (self.measure_box, t("shell.dashboard.measure")),
            (self.aggregation_box, t("shell.dashboard.operation")),
        ):
            box = QHBoxLayout()
            caption_label = QLabel(caption, self)
            caption_label.setObjectName("muted")
            box.addWidget(caption_label)
            box.addWidget(widget)
            header.addLayout(box)
        self.export_png_button = QPushButton(t("shell.dashboard.export_png"), self)
        self.export_png_button.setObjectName("dashExportPng")
        self.export_svg_button = QPushButton(t("shell.dashboard.export_svg"), self)
        self.export_svg_button.setObjectName("dashExportSvg")
        # أدوات الرأس بارتفاع الرأس نفسه: زر 30px في شريط 28px كان بيعبر خط الكارت
        # ويرسم فوق جسمه، يعني عنصر بيغطّي عنصر.
        tool_height = int(b_theme.tokens()["metrics"]["card_header_h"]) - 4
        for button in (self.export_png_button, self.export_svg_button):
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setFixedHeight(tool_height)
            button.setProperty("compact", True)
        # The button's own checked flag is not a path, so it is dropped here.
        self.export_png_button.clicked.connect(lambda _checked=False: self.export_png())
        self.export_svg_button.clicked.connect(lambda _checked=False: self.export_svg())
        self.edit_switch = Switch(t("shell.dashboard.edit_mode"), False, self)
        self.edit_switch.setObjectName("dashEditSwitch")
        self.edit_switch.toggled.connect(self._set_edit_mode)
        header.addWidget(self.edit_switch)
        self.bookmark_name = QLineEdit(self)
        self.bookmark_name.setObjectName("dashBookmarkName")
        self.bookmark_name.setPlaceholderText(t("shell.dashboard.bookmark_name"))
        self.bookmark_name.setMaximumWidth(150)
        self.bookmark_save = QPushButton(t("shell.dashboard.bookmark_save"), self)
        self.bookmark_save.setObjectName("dashBookmarkSave")
        self.bookmark_save.setCursor(Qt.CursorShape.PointingHandCursor)
        self.bookmark_save.clicked.connect(lambda _checked=False: self._save_named_view())
        self.bookmark_box = QComboBox(self)
        self.bookmark_box.setObjectName("dashBookmarkBox")
        self.bookmark_box.setMinimumWidth(130)
        self.bookmark_box.addItem("", "")
        self.bookmark_box.currentIndexChanged.connect(self._on_bookmark_chosen)
        self.bookmark_status = QLabel("", self)
        self.bookmark_status.setObjectName("muted")
        bookmark_widgets: tuple[QWidget, ...] = (
            self.bookmark_name,
            self.bookmark_save,
            self.bookmark_box,
            self.bookmark_status,
        )
        for bookmark_widget in bookmark_widgets:
            header.addWidget(bookmark_widget)
        layout.addLayout(header)

        self.cards_row = QHBoxLayout()
        self.cards_row.setSpacing(8)
        self.cards = [
            KpiCard(title, self)
            for title in (
                t("shell.dashboard.grand_total"),
                t("shell.dashboard.row_count"),
                t("shell.dashboard.avg"),
            )
        ]
        # الكتالوج: ارتفاع 60px، وعرض الكارت = (المحتوى − 40) ÷ 5، فثلاث كروت
        # مابيتمدّدوش على الشاشة كلها؛ الخانتين الفاضيتين بيفضلوا خلفية.
        height = int(b_theme.tokens()["metrics"]["kpi_card_h"])
        self.card_slots: list[QWidget] = []
        for card in self.cards:
            card.setFixedHeight(height)
            card.setMinimumWidth(0)
            slot = QWidget(self)
            slot_column = QVBoxLayout(slot)
            slot_column.setContentsMargins(0, 0, 0, 0)
            frame = QFrame(slot)
            frame.setObjectName("dashElementFrame")
            frame_column = QVBoxLayout(frame)
            # الإطار بيترسم على حد الإطار نفسه، فالمحتوى بيتزحزح جواه ٢px
            # عشان الحد يبان بدل ما الكارت يغطيه.
            frame_column.setContentsMargins(2, 2, 2, 2)
            frame_column.addWidget(card)
            frame.installEventFilter(self)
            card.installEventFilter(self)
            slot_column.addWidget(frame)
            self.cards_row.addWidget(slot, 1)
            self.card_slots.append(slot)
            self.element_frames.append(frame)
        # خانتان فاضيتان: خمس خانات في الصف، فالكروت مابيتمدّدوش على العرض كله.
        for _ in range(2):
            spare = QWidget(self)
            self.cards_row.addWidget(spare, 1)
            self.card_slots.append(spare)
        layout.addLayout(self.cards_row)

        self.chips_row = QHBoxLayout()
        self.chips_row.setSpacing(6)
        self.chips_row.addStretch(1)
        layout.addLayout(self.chips_row)

        self.chart = BarChart(self)
        # الرسم جوه كارت التصميم: رأس 28px بالعنوان وأدوات التصدير عليه،
        # بدل ما كان الرسم ملقوط في الشاشة والأزرار في صف عريض فوقه.
        self.chart_card = Card(
            t("shell.dashboard.chart_title", measure="", dimension="").strip(),
            theme_name,
            header=True,
            # جسم الكارت بيملا الارتفاع: الرسم هو المحتوى، مش سطر فوق فراغ.
            stretch=False,
        )
        # الرسم بيملا جسم الكارت بدل ما يقعد على ارتفاع محتواه ويسيب فراغ تحته.
        self.chart.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.chart_card.add(self.chart)
        # مسار المحرك: لما الكتالوج يطلب مارك مش أعمدة، الرسم بيتعمل بـviz.render
        # وبيتعرض هنا. `BarChart` بيفضل هو المسار الافتراضي وكل تفاعله زي ما هو.
        self.picture = QLabel(self.chart_card)
        self.picture.setObjectName("engineChart")
        self.picture.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.picture.setVisible(False)
        self.picture.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.chart_card.add(self.picture)
        self._mark: str = "bar"
        self._pixmap: QPixmap | None = None
        for button in (self.export_png_button, self.export_svg_button):
            self.chart_card.add_header_widget(button)
        # اللوحة بتزحزح الشبكة: الرسم بيفضل مرن والمحتوى بيضيق بمقدار عرض اللوحة،
        # بدل ما اللوحة تطفّي على الكروت.
        self.property_panel = self._build_property_panel()
        self.stage = QHBoxLayout()
        self.stage.setSpacing(8)
        self.stage.addWidget(self.chart_card, 1)
        self.stage.addWidget(self.property_panel)
        layout.addLayout(self.stage, 1)

        self.empty = QLabel(t("shell.dashboard.pick_measure"), self)
        self.empty.setObjectName("emptyHint")
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty.setVisible(False)
        # الرسالة والمعرض جوه كارت الرسم، مش معلّقين تحت الشاشة في الفراغ.
        self.chart_card.add(self.empty)

        # الحالة الفاضية بتعرض معرض القوالب الستة: أول ما الشاشة تفتح فاضية،
        # المعرض هو اللي بيقول للقارئ يبدأ منين بدل ما يسيبه قدام مربع فاضي.
        self.gallery = QWidget(self)
        self.gallery.setObjectName("templateGallery")
        gallery_column = QVBoxLayout(self.gallery)
        gallery_column.setContentsMargins(0, 8, 0, 0)
        gallery_column.setSpacing(8)
        # رسالة واحدة: السبب فوق (self.empty) وبعده اللي يعمله القارئ.
        # عنوان تاني «لا توجد عناصر بعد» كان بيتقري كإن فيه مشكلتين.
        self.empty_title = QLabel("", self.gallery)
        self.empty_title.setVisible(False)
        self.empty_hint = QLabel(t("shell.dashboard.empty_hint"), self.gallery)
        self.empty_hint.setObjectName("muted")
        gallery_column.addWidget(self.empty_title)
        gallery_column.addWidget(self.empty_hint)
        gallery_grid = QGridLayout()
        gallery_grid.setSpacing(8)
        self.template_buttons: dict[str, Any] = {}
        for position, (key, label, aggregation) in enumerate(_TEMPLATES):
            button = QPushButton(t(label), self.gallery)
            button.setObjectName(f"template-{key}")
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setMinimumHeight(56)
            # القالب بيختار تجميعه **وماركه**: اختيار القالب معناه اختيار شكل
            # الرسم، مش تجميع بس. «bar» بيرجّع المسار التفاعلي زي ما هو.
            button.clicked.connect(
                lambda _checked=False, chosen=aggregation, mark=_TEMPLATE_MARKS[key]: (
                    self.apply_template(chosen),
                    self.show_mark(mark),
                )
            )
            gallery_grid.addWidget(button, position // 3, position % 3)
            self.template_buttons[key] = button
        gallery_column.addLayout(gallery_grid)
        gallery_column.addStretch(1)
        self.gallery.setVisible(False)
        self.chart_card.add(self.gallery)

        self.chart.bar_clicked.connect(self._on_bar)
        self.dimension_box.currentTextChanged.connect(self._on_dimension)
        self.measure_box.currentTextChanged.connect(self._on_measure)
        self.aggregation_box.currentIndexChanged.connect(self._on_aggregation)
        if model is not None:
            self.set_model(model)

    # -- model -----------------------------------------------------------------

    def _build_property_panel(self) -> QFrame:
        """The 300px properties panel, hidden until a card is selected."""
        panel = QFrame(self)
        panel.setObjectName("dashPropertyPanel")
        panel.setFixedWidth(PANEL_WIDTH)
        panel.setVisible(False)
        column = QVBoxLayout(panel)
        column.setContentsMargins(12, 12, 12, 12)
        column.setSpacing(8)
        self.property_title = QLabel(t("shell.dashboard.properties"), panel)
        self.property_title.setObjectName("cardTitle")
        column.addWidget(self.property_title)
        self.property_title_caption = QLabel(t("shell.dashboard.card_title"), panel)
        self.property_title_caption.setObjectName("muted")
        column.addWidget(self.property_title_caption)
        self.property_title_field = QLineEdit(panel)
        self.property_title_field.setObjectName("dashPropertyTitleField")
        self.property_title_field.textEdited.connect(self._rename_selected)
        column.addWidget(self.property_title_field)
        self.property_value = QLabel("", panel)
        self.property_value.setObjectName("kpiValue")
        self.property_value.setVisible(False)
        column.addWidget(self.property_value)
        self.property_hint = QLabel(t("shell.dashboard.no_selection"), panel)
        self.property_hint.setObjectName("muted")
        self.property_hint.setWordWrap(True)
        column.addWidget(self.property_hint)
        column.addStretch(1)
        return panel

    def _set_edit_mode(self, enabled: bool) -> None:
        """Show the properties panel while editing, and take it away when done."""
        self._edit = bool(enabled)
        self.property_panel.setVisible(self._edit and self._selected is not None)
        for frame in list(self._handles):
            if self._edit and frame is self._selected:
                self._place_handle(frame)
            else:
                self._hide_handle(frame)

    def select_element(self, frame: QFrame) -> None:
        """Mark one element as selected and show its properties beside it."""
        for other in self.element_frames:
            other.setProperty("selected", other is frame)
            other.style().unpolish(other)
            other.style().polish(other)
        self._selected = frame
        index = self.element_frames.index(frame) if frame in self.element_frames else -1
        if 0 <= index < len(self.cards):
            card = self.cards[index]
            self.property_title.setText(card.title.text())
            self.property_title_field.setText(card.title.text())
            self.property_value.setText(card.value.text())
            self.property_value.setVisible(True)
            self.property_hint.setVisible(False)
        for other in list(self._handles):
            if other is not frame:
                self._hide_handle(other)
        if self._edit:
            self._place_handle(frame)
        self.property_panel.setVisible(self._edit)

    def resize_handle(self, frame: QFrame) -> ResizeHandle | None:
        """The grip on this element, when it has one and it is on screen."""
        handle = self._handles.get(frame)
        return handle if handle is not None and handle.isVisible() else None

    def _place_handle(self, frame: QFrame) -> ResizeHandle:
        """Put the grip at the element's bottom corner and show it.

        The grip belongs to the screen, not to the element: a child of the frame
        sits under the card that fills it, so the reader could not see the one
        control that says the element can be resized.
        """
        handle = self._handles.get(frame)
        if handle is None:
            handle = ResizeHandle(frame, self)
            handle.dragged.connect(lambda width, target=frame: self._apply_width(target, width))
            self._handles[frame] = handle
        handle.set_theme(self._theme)
        self._move_handle(frame, handle)
        handle.raise_()
        handle.show()
        return handle

    def _move_handle(self, frame: QFrame, handle: ResizeHandle) -> None:
        """Park the grip on the element's own bottom corner."""
        corner = frame.mapTo(self, QPoint(0, max(0, frame.height() - HANDLE_SIZE)))
        handle.move(corner)

    def _hide_handle(self, frame: QFrame) -> None:
        """Take the grip off an element that is no longer being edited."""
        handle = self._handles.get(frame)
        if handle is not None:
            handle.hide()

    def _apply_width(self, frame: QFrame, width: int) -> int:
        """Give the element the width the reader dragged it to, inside usable bounds.

        The width is fixed rather than a stretch factor: the row keeps handing the
        rest of its space to the elements the reader has not touched.
        """
        index = self.element_frames.index(frame) if frame in self.element_frames else -1
        if not 0 <= index < len(self.card_slots):
            return 0
        slot = self.card_slots[index]
        wanted = max(MIN_ELEMENT_WIDTH, int(width))
        slot.setMinimumWidth(wanted)
        slot.setMaximumWidth(wanted)
        layout = self.layout()
        if layout is not None:
            layout.activate()
        handle = self._handles.get(frame)
        if handle is not None and handle.isVisible():
            self._move_handle(frame, handle)
            handle.raise_()
        return wanted

    def resizeEvent(self, event: Any) -> None:  # noqa: N802 - Qt API
        """Keep every grip at its element's corner, and the engine picture at the card's size."""
        super().resizeEvent(event)
        for frame, handle in self._handles.items():
            if handle.isVisible():
                self._move_handle(frame, handle)
                handle.raise_()
        self._fit_picture()

    def _rename_selected(self, text: str) -> str:
        """The panel's title field renames the card it is showing.

        The field is the card's own title, so typing in it is the edit: the card
        header and the panel say the same thing the moment the reader types. With
        no card selected there is nothing to rename and the field does nothing.
        """
        if self._selected is None:
            return ""
        index = (
            self.element_frames.index(self._selected)
            if self._selected in self.element_frames
            else -1
        )
        if not 0 <= index < len(self.cards):
            return ""
        cleaned = " ".join(str(text).split()) or self.cards[index].title.text()
        self.cards[index].title.setText(cleaned)
        self.property_title.setText(cleaned)
        return cleaned

    def eventFilter(self, watched: Any, event: Any) -> bool:  # noqa: N802 - Qt API
        """A press selects the element it landed on, but only while editing."""
        from PySide6.QtCore import QEvent  # noqa: PLC0415 - Qt enum, used once

        if self._edit and event.type() == QEvent.Type.MouseButtonPress:
            for frame in self.element_frames:
                if watched is frame or frame.isAncestorOf(watched):
                    self.select_element(frame)
                    return True
        return super().eventFilter(watched, event)

    def set_model(self, model: Any) -> int:
        """Fill the choices from a table's own columns and draw the first view."""
        self._model = model
        self._filters = {}
        text_columns = [name for name in model.columns if name not in model.numeric_columns()]
        numeric = model.numeric_columns()
        self.dimension_box.blockSignals(True)
        self.measure_box.blockSignals(True)
        self.dimension_box.clear()
        self.dimension_box.addItems(text_columns or model.columns)
        self.measure_box.clear()
        self.measure_box.addItems(numeric)
        self.dimension_box.blockSignals(False)
        self.measure_box.blockSignals(False)
        self._dimension = self.dimension_box.currentText()
        self._measure = self.measure_box.currentText()
        return self.refresh()

    def set_theme(self, mode: str) -> None:
        """Paint the chart and the grips in the window's mode."""
        self._theme = mode
        self.chart.set_theme(mode)
        for handle in self._handles.values():
            handle.set_theme(mode)

    # -- the query -------------------------------------------------------------

    def _where(self) -> tuple[str, list[Any]]:
        """The filters as a WHERE clause, with the table's own filters included."""
        clauses: list[str] = []
        params: list[Any] = []
        if self._model is not None:
            table_where, table_params = self._model.where_clause()
            if table_where:
                clauses.append(table_where.removeprefix(" WHERE "))
                params.extend(table_params)
        for field, value in self._filters.items():
            clauses.append(f"CAST({_ident(field)} AS VARCHAR) = ?")
            params.append(value)
        if not clauses:
            return "", []
        return " WHERE " + " AND ".join(clauses), params

    def series(self) -> list[tuple[str, float]]:
        """The bars: the measure grouped by the dimension, biggest first.

        ``MAX_BARS`` counts bars, not groups: the groups past the last bar are
        added up into one «أخرى» bar, so the bars still add up to the total the
        card above them shows. Truncating instead of folding was the defect: the
        bars summed to 2,350 while the card read 5,851 on the same screen.
        """
        if self._model is None or not self._dimension or not self._measure:
            return []
        where, params = self._where()
        expression = self._expression()
        label = f"CAST({_ident(self._dimension)} AS VARCHAR)"
        # عمود تاريخ بيتقري بترتيب الزمن: الترتيب بالمبلغ بيبعتر الشهور، والقارئ
        # يشوف اتجاه مش موجود. أي عمود تاني يفضل الأكبر الأول، لأن ده ترتيب
        # المقارنة اللي القارئ متوقعه.
        if self._dimension_is_temporal():
            grouping = _ident(self._dimension)
            ordering = f"ORDER BY {_ident(self._dimension)} ASC NULLS LAST"
        else:
            grouping = "1"
            ordering = "ORDER BY 2 DESC NULLS LAST"
        # Every identifier is quoted by _ident and every value is bound.
        sql = (
            f"SELECT {label} AS label, {expression} AS value "
            f"FROM {self._model.source}{where} "
            f"GROUP BY {grouping} {ordering} LIMIT {MAX_BARS}"
        )
        rows = self._model.query(sql, params)
        bars = [(str(name), float(value or 0)) for name, value in rows]
        rest = self._rest_total([name for name, _value in bars], where, params, expression, label)
        if rest is not None:
            bars.append((t("shell.dashboard.other"), rest))
        return bars

    def _dimension_is_temporal(self) -> bool:
        """True when the dimension holds dates, by its type and then by its values.

        السؤال بيتسأل في مكان واحد (`omni.dataset.temporal`): عمود نصي قيمه
        كلها تواريخ ISO هو عمود تاريخ متنكّر — ملفات Excel وCSV بتوصل كده.
        """
        if self._model is None or not self._dimension:
            return False
        return is_temporal_column(self._model.query, self._model.source, self._dimension)

    def _rest_total(
        self, shown: list[str], where: str, params: list[Any], expression: str, label: str
    ) -> float | None:
        """What the groups past the last bar add up to, or None when none are left.

        The bar is only added when the query really was cut short, so a table
        with exactly ``MAX_BARS`` groups draws no empty «أخرى» bar.
        """
        if len(shown) < MAX_BARS:
            return None
        placeholders = ", ".join("?" for _ in shown)
        clause = f"{where} AND " if where else " WHERE "
        # Every identifier is quoted by _ident and every value is bound.
        sql = (
            f"SELECT {expression} FROM {self._model.source}{clause}{label} NOT IN ({placeholders})"
        )
        rows = self._model.query(sql, [*params, *shown])
        total = float(rows[0][0] or 0) if rows else 0.0
        return total or None

    def _expression(self) -> str:
        """The aggregate the reader chose, over the measure column."""
        column = _ident(self._measure)
        if self._aggregation == "count":
            return f"count({column})"
        if self._aggregation == "avg":
            return f"avg({column})"
        return f"sum({column})"

    def totals(self) -> dict[str, float]:
        """The three cards: the aggregate, the rows behind it, and their average."""
        if self._model is None or not self._measure:
            return {}
        where, params = self._where()
        sql = (
            f"SELECT {self._expression()}, count(*), avg({_ident(self._measure)}) "
            f"FROM {self._model.source}{where}"
        )
        row = self._model.query(sql, params)
        if not row:
            return {}
        total, rows, average = row[0]
        return {
            "total": float(total or 0),
            "rows": float(rows or 0),
            "average": float(average or 0),
        }

    def _refresh_chart_title(self) -> None:
        """عنوان كارت الرسم بيقول اللي مرسوم فعلًا: المقياس والبُعد الحاليين."""
        if not self._measure or not self._dimension:
            return
        self.chart_card.set_title(
            t("shell.dashboard.chart_title", measure=self._measure, dimension=self._dimension)
        )

    def refresh(self) -> int:
        """Redraw the cards and the bars, and say whether there was anything to draw."""
        self._refresh_chart_title()
        if self._model is None:
            self._show_empty(t("shell.dashboard.open_project_first"))
            return 0
        numeric = self._model.numeric_columns()
        if not numeric:
            self._show_empty(t("shell.dashboard.no_numeric_column"))
            return 0
        try:
            series = self.series()
            totals = self.totals()
        except Exception:  # a query that fails leaves no figures, not the last good ones
            self._show_empty(t("shell.dashboard.query_failed"))
            self.chart.set_series([])
            return 0
        if not series:
            self._show_empty(t("shell.dashboard.no_data_in_range"))
            self.chart.set_series([])
            return 0
        self.empty.setVisible(False)
        self.gallery.setVisible(False)
        self.chart.setVisible(True)
        for card in self.cards:
            card.setVisible(True)
        self.chart.set_series(series)
        self.chart.set_highlight(self._filters.get(self._dimension, ""))
        if totals:
            # نفس صيغة الخلية في الجدول: فاصلة الآلاف وخانتين للكسر.
            self.cards[0].set_value(_unified(totals["total"], "money"), "", "flat")
            self.cards[1].set_value(f"{int(totals['rows']):,}", "", "flat")
            self.cards[2].set_value(_unified(totals["average"], "money"), "", "flat")
            # الرقم الطويل بيوسّع الكارت: عرضه الأدنى = عرض محتواه، وإلا الرقم
            # بيدفع العنوان بره حدود الكارت والكلمة بتتقص.
            for card in self.cards:
                card.setMinimumWidth(0)
        self._rebuild_chips()
        return len(series)

    def show_mark(self, mark: str) -> bool:
        """ارسم سلسلة الكارت بمارك من ماركات المحرك. ارجّع True لو الرسم حصل.

        المسار ده هو اللي الكتالوج بيطلبه. `BarChart` بيفضل للتفاعل: المارك
        الافتراضي «bar» بيرجّع الشاشة ليه بالكامل (hover واختيار وتحجيم)، وأي
        مارك تاني بيرسم صورة من `viz.render` في نفس الكارت. لو المحرك رفض
        المارك، الكارت بيرجع لأعمدة ومش بيسكت: الرسالة بتتحط في التلميح.
        """
        from omni.ui.shell.dashboard_export import _chart  # noqa: PLC0415
        from omni.viz.design_style import ChartStyle  # noqa: PLC0415 - ثقيل، بيتحمّل عند الطلب
        from omni.viz.models import MarkType  # noqa: PLC0415
        from omni.viz.render import RenderError, render  # noqa: PLC0415

        series = self.chart.series()
        if mark == "bar" or not series:
            self._mark = "bar"
            self.picture.setVisible(False)
            self.picture.clear()
            self.chart.setVisible(True)
            return False
        try:
            # البصمة لازم تكون ٦٤ خانة سداسية عشرية زي ما العقد بيقول؛ بصمة
            # الشاشة الحقيقية بتتحسب من بياناتها، وهنا بنستخدم اللي عندها.
            digest = getattr(getattr(self, "_model", None), "dataset_hash", "") or ""
            if not (len(digest) == _SHA256_HEX_LENGTH and all(c in _HEX_DIGITS for c in digest)):
                digest = hashlib.sha256(repr(series).encode("utf-8")).hexdigest()
            spec = _chart(self, series, digest)
            spec = spec.model_copy(update={"mark": MarkType(mark)})
            # سطر المصدر على الشاشة اسم ملف، مش بصمة: المحاسب مش هيقدر يعمل
            # حاجة بـ`21d53c4e...`. البصمة مكانها التقرير اللي بيتصدّر.
            source_name = self._source_name()
            if source_name:
                spec = spec.model_copy(update={"provenance_node_id": source_name})
            target = scratch_folder("dash") / f"card-{scratch_number()}.png"
            # الكارت بيعرض العنوان فوق الصورة، فالصورة مش بتعيده؛ وسطر المصدر
            # بيتشال لو مفيش اسم، وأرقام المحور بتتجمّع بفاصلة زي كروت الإجمالي.
            style = ChartStyle(show_title=False, show_caption=True, show_source=bool(source_name))
            render(
                spec,
                [{"label": label, "value": value} for label, value in series],
                target,
                style=style,
            )
        except (RenderError, ValueError) as error:
            self._mark = "bar"
            self.picture.setVisible(False)
            self.chart.setVisible(True)
            self.picture.setToolTip(str(error))
            return False
        self._mark = mark
        # الصورة بتتحفظ وبعدين بتتحجّم على قد الكارت بالنسبة والطول: `setPixmap`
        # لوحده بيرسمها بحجمها الأصلي ويقصّ الأطراف، وأطراف الرسم هي المحاور
        # وأرقامها وأسماء البنود — يعني الكارت كان بيعرض خط على ورق.
        self._pixmap = QPixmap(str(target))
        self.picture.setToolTip("")
        self.chart.setVisible(False)
        self.picture.setVisible(True)
        self._fit_picture()
        return True

    def _source_name(self) -> str:
        """اسم الملف المفتوح، أو نص فاضي لما الشاشة مش عارفة مصدرها."""
        window = self.window()
        label = str(getattr(window, "_dataset_label", "") or "")
        if label == t("shell.controller.dataset_fallback"):
            return ""
        return label

    def _fit_picture(self) -> None:
        """حجّم صورة المحرك على قد الكارت من غير ما تقصّ محاورها."""
        pixmap = getattr(self, "_pixmap", None)
        if pixmap is None or pixmap.isNull():
            return
        size = self.picture.size()
        if size.width() < MIN_PICTURE_SIDE or size.height() < MIN_PICTURE_SIDE:
            return
        scaled = pixmap.scaled(
            size,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        self.picture.setPixmap(scaled)

    def mark(self) -> str:
        """المارك اللي الكارت بيرسمه دلوقتي."""
        return self._mark

    def apply_template(self, aggregation: str) -> int:
        """قالب = اختيار تجميع جاهز على البيانات المفتوحة، وبيرسم على طول."""
        keys = [self.aggregation_box.itemData(i) for i in range(self.aggregation_box.count())]
        if aggregation in keys:
            self.aggregation_box.setCurrentIndex(keys.index(aggregation))
        self._aggregation = aggregation
        return self.refresh()

    def _show_empty(self, text: str) -> None:
        """Say why there is nothing to draw, instead of an empty box."""
        self.empty.setText(text)
        self.empty.setVisible(True)
        self.gallery.setVisible(True)
        self.chart.setVisible(False)
        # كروت المؤشرات بتتشال في الحالة الفاضية: كارت بيطبع «—» بيتقري فراغ.
        for card in self.cards:
            card.setVisible(False)

    # -- export ----------------------------------------------------------------

    def export_png(self, path: str | Path | None = None) -> Path | None:
        """Write the chart as a PNG, and hand back where it went."""
        target = Path(path) if path is not None else self._ask_path("png")
        if target is None:
            return None
        target = target.with_suffix(".png")
        if not self.chart.grab().save(str(target), "PNG"):
            raise OSError(f"could not write {target}")
        return target

    def export_svg(self, path: str | Path | None = None) -> Path | None:
        """Write the chart as a vector SVG, so it scales in a report."""
        target = Path(path) if path is not None else self._ask_path("svg")
        if target is None:
            return None
        target = target.with_suffix(".svg")
        generator = QSvgGenerator()
        generator.setFileName(str(target))
        generator.setSize(QSize(self.chart.width(), self.chart.height()))
        generator.setViewBox(self.chart.rect())
        generator.setTitle("OmniAnalyzer")
        painter = QPainter()
        painter.begin(generator)
        try:
            self.chart.render(painter, QPoint(0, 0))
        finally:
            painter.end()
        return target

    def _ask_path(self, suffix: str) -> Path | None:
        """Ask where to write, and say nothing was chosen by returning nothing."""
        chosen, _selected = QFileDialog.getSaveFileName(
            self,
            t("shell.dashboard.export_dashboard"),
            str(Path.home() / f"{t('shell.dashboard.file_prefix')}{suffix}"),
            f"*.{suffix}",
        )
        return Path(str(chosen)) if chosen else None

    # -- filters ---------------------------------------------------------------

    def chart_state(self) -> dict[str, str]:
        """What the chart is drawn from: the grouping, the measure and the operation."""
        return {
            "dimension": self._dimension,
            "measure": self._measure,
            "aggregation": self._aggregation,
        }

    def restore_state(
        self, *, filters: dict[str, str] | None = None, chart: dict[str, str] | None = None
    ) -> int:
        """Put saved filters and chart settings back, over the columns that are there.

        A setting whose column is not in the open table is dropped rather than
        applied: a filter on a column that is not there would empty the screen,
        and an empty screen reads as lost data.
        """
        columns = set(getattr(self._model, "columns", []) or [])
        if chart:
            dimension = str(chart.get("dimension", ""))
            measure = str(chart.get("measure", ""))
            if dimension in columns and measure in columns:
                self._dimension = dimension
                self._measure = measure
                self._aggregation = str(chart.get("aggregation", "sum"))
        for field, value in dict(filters or {}).items():
            if field in columns:
                self._filters[field] = str(value)
        return self.refresh()

    def bookmarks(self) -> list[str]:
        """The views saved on this screen, in the order they were saved."""
        return list(self._views)

    def save_bookmark(self, name: str) -> str:
        """Keep the active filters and the chart settings under a name.

        A view is the two things that make the screen show what the reader sees:
        the filters narrowing it and the grouping, measure and operation behind
        the bars. Nothing else is stored, so nothing else can come back stale.
        """
        cleaned = " ".join(str(name).split())
        if not cleaned:
            raise ValueError("a saved view needs a name")
        self._views[cleaned] = {
            "filters": dict(self.active_filters()),
            "chart": dict(self.chart_state()),
        }
        self._rebuild_bookmark_box()
        self.bookmark_status.setText(t("shell.dashboard.bookmark_saved", name=cleaned))
        return cleaned

    def apply_bookmark(self, name: str) -> int:
        """Put a saved view back: its filters and its chart, over the columns that are open.

        A view saved on a table with a column the open table does not have comes
        back without that part: restore_state drops it rather than emptying the
        screen.
        """
        saved = self._views.get(name)
        if saved is None:
            self.bookmark_status.setText(t("shell.dashboard.bookmark_missing", name=name))
            return 0
        self._filters.clear()
        count = self.restore_state(filters=saved["filters"], chart=saved["chart"])
        self.bookmark_status.setText(t("shell.dashboard.bookmark_applied", name=name))
        return count

    def bookmarks_state(self) -> list[Bookmark]:
        """العروض المحفوظة في الشكل اللي ملف المشروع بيكتبه.

        العرض اللي الشاشة بتحفظه = الفلاتر + إعدادات الرسم. الشكل في
        ``viz.dashboard.Bookmark`` بيسمّي الفلاتر ``selections`` (قيمة لكل
        عمود) وإعدادات الرسم ``parameters``، فالنقل بينهم مباشر.
        """
        saved: list[Bookmark] = []
        for name, view in self._views.items():
            filters = dict(view.get("filters", {}))
            chart = dict(view.get("chart", {}))
            saved.append(
                Bookmark(
                    name=name,
                    selections={str(field): [str(value)] for field, value in filters.items()},
                    parameters={str(key): str(value) for key, value in chart.items()},
                )
            )
        return saved

    def set_bookmarks(self, bookmarks: list[Bookmark]) -> int:
        """حمّل العروض اللي جاية من ملف المشروع، وحدّث القايمة اللي القارئ بيختار منها."""
        self._views.clear()
        for bookmark in bookmarks:
            filters = {
                str(field): str(values[0])
                for field, values in bookmark.selections.items()
                if values
            }
            self._views[bookmark.name] = {
                "filters": filters,
                "chart": {str(key): str(value) for key, value in bookmark.parameters.items()},
            }
        self._rebuild_bookmark_box()
        return len(self._views)

    def delete_bookmark(self, name: str) -> bool:
        """Forget a saved view, and take it out of the list the reader picks from."""
        if self._views.pop(name, None) is None:
            return False
        self._rebuild_bookmark_box()
        self.bookmark_status.setText(t("shell.dashboard.bookmark_deleted", name=name))
        return True

    def _save_named_view(self) -> str | None:
        """The save button: keep the view under the name in the field, or say why not."""
        name = self.bookmark_name.text().strip()
        if not name:
            self.bookmark_status.setText(t("shell.dashboard.bookmark_needs_name"))
            return None
        saved = self.save_bookmark(name)
        self.bookmark_name.clear()
        return saved

    def _on_bookmark_chosen(self, index: int) -> int:
        """Picking a saved view from the list puts it back on the screen."""
        name = self.bookmark_box.itemText(index)
        return self.apply_bookmark(name) if name else 0

    def _rebuild_bookmark_box(self) -> None:
        """One entry per saved view, the newest last, behind an empty first row."""
        was_blocked = self.bookmark_box.blockSignals(True)
        try:
            self.bookmark_box.clear()
            self.bookmark_box.addItem("", "")
            for name in self._views:
                self.bookmark_box.addItem(name, name)
        finally:
            self.bookmark_box.blockSignals(was_blocked)

    def filter_by(self, field: str, value: str) -> int:
        """Narrow the dashboard to one value and redraw everything."""
        self._filters[field] = value
        return self.refresh()

    def clear_filter(self, field: str | None = None) -> int:
        """Take one filter back, or all of them."""
        if field is None:
            self._filters.clear()
        else:
            self._filters.pop(field, None)
        return self.refresh()

    def active_filters(self) -> dict[str, str]:
        """What is narrowing the dashboard right now."""
        return dict(self._filters)

    def chips(self) -> list[QPushButton]:
        """The chips on screen, one per active filter."""
        found: list[QPushButton] = []
        for index in range(self.chips_row.count()):
            item = self.chips_row.itemAt(index)
            widget = item.widget() if item is not None else None
            if isinstance(widget, QPushButton):
                found.append(widget)
        return found

    def _rebuild_chips(self) -> None:
        """One chip per active filter, each of which takes its filter back."""
        for chip in self.chips():
            self.chips_row.removeWidget(chip)
            chip.deleteLater()
        for field, value in self._filters.items():
            chip = QPushButton(f"{field}: {value}  ✕", self)
            chip.setObjectName("filterChip")
            chip.setCursor(Qt.CursorShape.PointingHandCursor)
            chip.clicked.connect(lambda _checked=False, name=field: self.clear_filter(name))
            self.chips_row.insertWidget(self.chips_row.count() - 1, chip)

    def _on_bar(self, index: int) -> int:
        """A press on a bar narrows the dashboard to that category."""
        series = self.chart.series()
        if not 0 <= index < len(series):
            return 0
        return self.filter_by(self._dimension, series[index][0])

    def _on_dimension(self, name: str) -> int:
        """A new grouping redraws the bars."""
        if not name or name == self._dimension:
            return 0
        self._dimension = name
        self._filters.pop(name, None)
        return self.refresh()

    def _on_measure(self, name: str) -> int:
        """A new measure redraws the bars and the cards."""
        if not name or name == self._measure:
            return 0
        self._measure = name
        return self.refresh()

    def _on_aggregation(self, index: int) -> int:
        """A new operation redraws with it."""
        key = self.aggregation_box.itemData(index)
        if not key or key == self._aggregation:
            return 0
        self._aggregation = str(key)
        return self.refresh()


def _ident(name: str) -> str:
    """Quote one identifier the way the rest of the query layer does."""
    return '"' + str(name).replace('"', '""') + '"'


def _number_text(value: float) -> str:
    """A figure on a chart: القاعدة الوحيدة في `omni.format.numbers`.

    قبل كده كانت بتقرّب لخانتين بصيغة مكتوبة بإيدها، فعمود كثافة قيمته
    0.003785 كان بيطلع 0.00:
    رقم بيقول صفر وهو مش صفر.
    """
    # خلية صغيرة على الشاشة: دقة كفاية لأول رقم معنوي، وبحد أقصى ٤ خانات.
    return _unified(value, "number", max_places=4)
