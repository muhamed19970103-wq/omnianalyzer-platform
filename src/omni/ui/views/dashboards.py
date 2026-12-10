"""The dashboards screen: one project bar, one grid of items, one properties panel.

The mock this follows puts the whole screen under a single 38-pixel project bar
and a 26-pixel steps bar, then a 40-pixel tab strip and a 30-pixel filter strip.
Every command the old screen offered still has a home here: the project bar
carries add, export, share and refresh, the tab strip carries view and edit, and
the properties panel carries the source, measure, operation, dimension and
aggregation the old editor had.
"""

from __future__ import annotations

import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from omni import __version__
from omni.branding.catalog import t
from omni.ui import b_theme
from omni.ui.scratch import scratch_folder, scratch_number
from omni.ui.shell.b_shell import KpiCard
from omni.viz.design_style import ChartStyle, for_mode
from omni.viz.design_style import register as register_palettes
from omni.viz.models import (
    Axis,
    Channel,
    ChartSpec,
    DataRef,
    FieldRef,
    Integrity,
    MarkType,
    Theme,
)
from omni.viz.render import render

#: Every frame height on this screen comes from the design's own token file.
METRICS = b_theme.tokens()["metrics"]
PROJECT_BAR_HEIGHT = int(METRICS["project_bar_height"])
TABS_BAR_HEIGHT = int(METRICS["ribbon_tabs_height"])
CHIPS_BAR_HEIGHT = int(METRICS["table"]["filter_row_height"])
KPI_ROW_HEIGHT = int(METRICS["kpi_card_height"])
CARD_HEAD_HEIGHT = int(METRICS["card_header_height"])
TABLE_ROW_HEIGHT = int(METRICS["table"]["row_height"])
STATUS_BAR_HEIGHT = int(METRICS["status_bar_height"])
PANEL_WIDTH = 300
#: The four states a screen can be in.
STATE_READY = "ready"
STATE_EMPTY = "empty"
STATE_LOADING = "loading"
STATE_ERROR = "error"

#: No alert rows of this screen's own. Every row here used to be a sentence
#: written into the code with a figure inside it, and a reader takes such a
#: figure for their own books. Rows come from the engine, or the table is empty.
ALERTS: tuple[tuple[str, str, str, str], ...] = ()

#: The four tones a row can carry, in the words a reader sees.
TONE_TEXT = {"bad": "خطر", "warn": "تحذير", "info": "معلومة", "ok": "تم"}

#: The source line that used to sit inside the figure, now a card footer.
SOURCE_NOTE = "mode=dash · مصدر الأرقام"

#: The expense split the design draws as a donut. Empty until the screen is
#: given a table: four invented slices used to add up to a figure nobody owned.
SLICES: list[dict[str, Any]] = []

#: The tokens and the palettes they publish, loaded once per process.
_TOKEN_CACHE: dict[str, dict[str, Any]] = {}


def _tokens() -> dict[str, Any]:
    """The design tokens, with both modes published as chart palettes."""
    if not _TOKEN_CACHE:
        tokens = b_theme.tokens()
        register_palettes(tokens)
        _TOKEN_CACHE["tokens"] = tokens
    return _TOKEN_CACHE["tokens"]


def _style(mode: str) -> ChartStyle:
    """The chart style for one mode, straight from the tokens."""
    return for_mode(_tokens(), mode)


class _ChartLabel(QLabel):
    """A chart image that rescales itself to the width its card gives it."""

    def __init__(self, parent: QWidget | None = None) -> None:
        """Start empty; an image arrives from refresh()."""
        super().__init__(parent)
        self._source: QPixmap | None = None
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setMinimumSize(0, 0)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)

    def set_image(self, path: Path) -> bool:
        """Show one rendered chart, scaled to the width the card has now."""
        pixmap = QPixmap(str(path))
        if pixmap.isNull():
            return False
        self._source = pixmap
        self._rescale()
        return True

    def _rescale(self) -> None:
        """Fit the source image to the current width without stretching it."""
        if self._source is None:
            return
        width = max(self.width(), 120)
        mode = Qt.TransformationMode.SmoothTransformation
        self.setPixmap(self._source.scaledToWidth(width, mode))

    def resizeEvent(self, event: Any) -> None:  # noqa: N802 - Qt's spelling
        """Follow the card when the window changes size."""
        super().resizeEvent(event)
        self._rescale()


def _card(
    title: str,
    body: QWidget,
    height: int,
    *,
    footer: str = "",
    badge: str = "",
    icon: str = "",
) -> QFrame:
    """One card: an icon, its title, a size badge, ⋯, then the body and a footer."""
    frame = QFrame()
    frame.setObjectName("Card")
    frame.setMinimumHeight(height)
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(0)
    head = QWidget(frame)
    head.setObjectName("CardHead")
    head.setFixedHeight(CARD_HEAD_HEIGHT)
    row = QHBoxLayout(head)
    row.setContentsMargins(8, 0, 6, 0)
    row.setSpacing(6)
    if icon:
        mark = QLabel(icon, head)
        mark.setObjectName("CardIcon")
        row.addWidget(mark)
    header = QLabel(title, head)
    header.setObjectName("CardTitle")
    row.addWidget(header)
    row.addStretch(1)
    if badge:
        size = QLabel(badge, head)
        size.setObjectName("CardSub")
        row.addWidget(size)
    more = QToolButton(head)
    more.setObjectName("Ghost")
    more.setText("⋯")
    more.setToolTip("خيارات العنصر")
    row.addWidget(more)
    layout.addWidget(head)
    layout.addWidget(body, 1)
    if footer:
        note = QLabel(footer, frame)
        note.setObjectName("CardFoot")
        note.setFixedHeight(int(METRICS["card_footer_height"]))
        layout.addWidget(note)
    return frame


#: The old shell's commands, kept reachable from the project bar's ⋯ menu.
MORE_COMMANDS = (
    ("theme", "تبديل الثيم"),
    ("search", "بحث"),
    ("filter", "تصفية"),
    ("import", "استيراد ملف"),
    ("export", "تصدير Excel"),
    ("dashboard", "لوحة التحليل"),
    ("pipeline", "خط المعالجة"),
    ("review_queue", "قائمة المراجعة"),
)


class DashboardsScreen(QWidget):
    """The dashboards screen the mock describes, built from tokens only."""

    #: A command the old shell carried, asked for by key from the ⋯ menu.
    command_requested = Signal(str)

    def __init__(self, model: Any = None, theme_name: str = "light", window: Any = None) -> None:
        """Hold the state; the widget tree is built when the screen is first shown.

        Building it up front cost every window build about a third of a second,
        and most windows never open this screen.
        """
        super().__init__(parent=window)
        self._model = model
        self._theme = theme_name
        self._folder = scratch_folder("dash")
        self._scratch = scratch_number()
        self.setObjectName("DashboardsScreen")
        self._outer = QVBoxLayout(self)
        self._outer.setContentsMargins(0, 0, 0, 0)
        self._outer.setSpacing(0)
        self._built = False
        self._drawn = False
        self.kpis: list[KpiCard] = []
        self.fields: dict[str, QComboBox] = {}
        self.properties: QWidget | None = None
        self.alerts: QTableWidget | None = None
        self.status: QLabel | None = None
        self.bars: _ChartLabel | None = None
        self.donut: _ChartLabel | None = None
        self.trend: _ChartLabel | None = None

    def _build(self) -> None:
        """Build every region top to bottom, once."""
        if self._built:
            return
        self._built = True
        # The design shows the properties panel, so the screen opens in edit mode.
        self._editing = True
        self._state = STATE_READY
        self._outer.addWidget(self._project_bar())
        self._outer.addWidget(self._tabs_bar())
        self._outer.addWidget(self._chips_bar())
        body = QHBoxLayout()
        body.setContentsMargins(8, 8, 8, 8)
        body.setSpacing(8)
        self.grid_view = self._grid()
        self.stack = QStackedWidget(self)
        self.stack.addWidget(self.grid_view)
        self.state_panel = self._state_panel()
        self.stack.addWidget(self.state_panel)
        body.addWidget(self.stack, 1)
        self.properties = self._properties_panel()
        body.addWidget(self.properties)
        self._outer.addLayout(body, 1)
        self._outer.addWidget(self._status_bar())

    def showEvent(self, event: Any) -> None:  # noqa: N802 - Qt's spelling
        """Build on the first show, then draw the charts that waited for it."""
        super().showEvent(event)
        self._build()
        if not self._drawn:
            self.refresh()

    # ---------- the five bars ----------
    def _project_bar(self) -> QWidget:
        bar = QFrame()
        bar.setObjectName("ProjectBar")
        bar.setFixedHeight(PROJECT_BAR_HEIGHT)
        row = QHBoxLayout(bar)
        row.setContentsMargins(10, 0, 10, 0)
        row.setSpacing(8)
        icon = QLabel("▦", bar)
        icon.setObjectName("NavIcon")
        name = QLabel("لوحة المراجعة التنفيذية", bar)
        name.setObjectName("ProjectTitle")
        chip = QLabel("منشورة", bar)
        chip.setObjectName("Chip")
        # The project's row count and item count used to be typed here. They are
        # facts about the open table, so they read «—» until the screen has one.
        meta = QLabel("—", bar)
        meta.setObjectName("ProjectMeta")
        search = QLineEdit(bar)
        search.setObjectName("SearchBox")
        search.setPlaceholderText(t("shell.search.placeholder"))
        search.setMaximumWidth(240)
        row.addWidget(icon)
        row.addWidget(name)
        row.addWidget(chip)
        row.addWidget(meta)
        row.addStretch(1)
        row.addWidget(search)
        self.buttons: dict[str, QPushButton] = {}
        for key in ("add_item", "export", "share", "refresh"):
            button = QPushButton(t(f"shell.dashboards.{key}"), bar)
            button.setObjectName("Primary" if key == "add_item" else "Ghost")
            button.setProperty("kind", "primary" if key == "add_item" else "ghost")
            row.addWidget(button)
            self.buttons[key] = button
        self.buttons["export"].clicked.connect(self.export_current)
        self.buttons["refresh"].clicked.connect(lambda _checked=False: self.refresh())
        more = QToolButton(bar)
        more.setObjectName("Ghost")
        more.setText("⋯")
        more.setToolTip("أوامر أخرى")
        more.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        menu = QMenu(more)
        for key, label in MORE_COMMANDS:
            action = menu.addAction(label)
            action.triggered.connect(
                lambda _checked=False, name=key: self.command_requested.emit(name)
            )
        more.setMenu(menu)
        row.addWidget(more)
        return bar

    def _tabs_bar(self) -> QWidget:
        bar = QFrame()
        bar.setObjectName("TabsBar")
        bar.setFixedHeight(TABS_BAR_HEIGHT)
        row = QHBoxLayout(bar)
        row.setContentsMargins(10, 0, 10, 0)
        row.setSpacing(6)
        for index, label in enumerate(
            ("لوحة المراجعة التنفيذية", "نظرة عامة", "الميزانية", "التدفق النقدي")
        ):
            tab = QPushButton(label, bar)
            tab.setObjectName("Tab")
            tab.setProperty("kind", "ghost")
            tab.setCheckable(True)
            tab.setChecked(index == 0)
            row.addWidget(tab)
        plus = QPushButton("+", bar)
        plus.setObjectName("Ghost")
        plus.setProperty("kind", "ghost")
        row.addWidget(plus)
        row.addStretch(1)
        self.mode_buttons: list[QPushButton] = []
        for label in ("عرض", "تحرير"):
            mode = QPushButton(label, bar)
            mode.setObjectName("Segment")
            mode.setCheckable(True)
            mode.setChecked(label == "تحرير")
            mode.clicked.connect(
                lambda _checked=False, edit=label == "تحرير": self.set_edit_mode(edit)
            )
            row.addWidget(mode)
            self.mode_buttons.append(mode)
        self.bookmarks: list[QPushButton] = []
        for label in ("⭐ افتراضي", "قبل الإقفال", "عرض المدير", "+ حفظ"):
            chip = QPushButton(label, bar)
            chip.setObjectName("Ghost")
            chip.setProperty("kind", "ghost")
            chip.clicked.connect(lambda _checked=False, name=label: self.save_bookmark(name))
            row.addWidget(chip)
            self.bookmarks.append(chip)
        return bar

    def _chips_bar(self) -> QWidget:
        bar = QFrame()
        bar.setObjectName("ChipsBar")
        bar.setFixedHeight(CHIPS_BAR_HEIGHT)
        row = QHBoxLayout(bar)
        row.setContentsMargins(10, 0, 10, 0)
        row.setSpacing(6)
        # An account number and a date range used to sit here as if a filter had
        # been applied. No filter is applied on a screen with no table, so the
        # strip offers the one chip that is true: add a filter.
        for label in ("فلتر آخر",):
            chip = QLabel(label, bar)
            chip.setObjectName("Chip" if label != "فلتر آخر" else "Ghost")
            row.addWidget(chip)
        row.addStretch(1)
        self.drill_label = QLabel(f"{t('shell.dashboards.drill')}: مجموعة ← حساب", bar)
        row.addWidget(self.drill_label)
        return bar

    # ---------- the grid ----------
    def _grid(self) -> QWidget:
        grid = QWidget()
        column = QVBoxLayout(grid)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(8)
        kpis = QHBoxLayout()
        kpis.setSpacing(8)
        self.kpis = []
        for title in ("صافي الربح", "فجوة مطابقة", "ملاحظات جودة", "زمن المعالجة"):
            card = KpiCard(title)
            card.setMinimumHeight(KPI_ROW_HEIGHT)
            card.setMaximumHeight(KPI_ROW_HEIGHT)
            kpis.addWidget(card)
            self.kpis.append(card)
        column.addLayout(kpis)
        charts = QHBoxLayout()
        charts.setSpacing(8)
        self.bars = _ChartLabel()
        self.donut = _ChartLabel()
        self.trend = _ChartLabel()
        charts.addWidget(
            _card(
                "أعلى الحسابات بالمصروف",
                self.bars,
                260,
                footer=SOURCE_NOTE,
                badge="—",
                icon="▮",
            ),
            2,
        )
        charts.addWidget(
            _card(
                "توزيع المصروفات",
                self.donut,
                260,
                footer=SOURCE_NOTE,
                badge="—",
                icon="◍",
            ),
            1,
        )
        column.addLayout(charts, 3)
        lower = QHBoxLayout()
        lower.setSpacing(8)
        lower.addWidget(
            _card(
                "الاتجاه الشهري",
                self.trend,
                240,
                footer=SOURCE_NOTE,
                badge="—",
                icon="◠",
            ),
            3,
        )
        self.alerts = QTableWidget(len(ALERTS), 4)
        self.alerts.setObjectName("AlertsTable")
        self.alerts.setHorizontalHeaderLabels(("النوع", "الحالة", "الوصف", "التاريخ"))
        self.alerts.verticalHeader().setVisible(False)
        self.alerts.setWordWrap(False)
        self.alerts.setTextElideMode(Qt.TextElideMode.ElideRight)
        for row, (kind, tone, text, when) in enumerate(ALERTS):
            kind_item = QTableWidgetItem(kind)
            kind_item.setToolTip(kind)
            self.alerts.setItem(row, 0, kind_item)
            tone_item = QTableWidgetItem(TONE_TEXT.get(tone, tone))
            tone_item.setToolTip(text)
            tone_item.setData(Qt.ItemDataRole.UserRole, tone)
            self.alerts.setItem(row, 1, tone_item)
            text_item = QTableWidgetItem(text)
            text_item.setToolTip(text)
            self.alerts.setItem(row, 2, text_item)
            self.alerts.setItem(row, 3, QTableWidgetItem(when))
        header = self.alerts.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        self.alerts.resizeRowsToContents()
        lower.addWidget(_card("أحدث التنبيهات", self.alerts, 240, badge="—", icon="⚑"), 2)
        column.addLayout(lower, 2)
        return grid

    def _state_panel(self) -> QWidget:
        """The screen when there is nothing to show, or while it loads, or after a failure."""
        panel = QFrame()
        panel.setObjectName("Card")
        column = QVBoxLayout(panel)
        column.setContentsMargins(24, 24, 24, 24)
        column.setSpacing(10)
        column.addStretch(1)
        self.state_label = QLabel(t("shell.dashboards.state.empty"), panel)
        self.state_label.setObjectName("StateText")
        self.state_label.setWordWrap(True)
        self.state_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        column.addWidget(self.state_label)
        self.retry = QPushButton(t("shell.dashboards.state.retry"), panel)
        self.retry.setProperty("kind", "primary")
        self.retry.setObjectName("Primary")
        self.retry.clicked.connect(lambda _checked=False: self.set_state(STATE_READY))
        column.addWidget(self.retry, 0, Qt.AlignmentFlag.AlignCenter)
        column.addStretch(1)
        return panel

    def set_state(self, state: str) -> str:
        """Show one of ready, empty, loading or error; hand back the state shown."""
        if not self._built:
            self._build()
        self._state = state
        if state == STATE_READY:
            self.stack.setCurrentWidget(self.grid_view)
            self._say(t("shell.dashboards.edit_off"))
            return state
        key = {
            STATE_EMPTY: "shell.dashboards.state.empty",
            STATE_LOADING: "shell.dashboards.state.loading",
            STATE_ERROR: "shell.dashboards.state.error",
        }[state]
        self.state_label.setText(t(key))
        self.retry.setVisible(state == STATE_ERROR)
        self.stack.setCurrentWidget(self.state_panel)
        self._say(t(key))
        return state

    def state(self) -> str:
        """Which state the screen is showing."""
        return getattr(self, "_state", STATE_READY)

    def set_edit_mode(self, on: bool) -> bool:
        """Show the properties panel only in edit mode, as the design does."""
        if not self._built:
            self._build()
        self._editing = on
        if self.properties is not None:
            self.properties.setVisible(on)
        for mode in getattr(self, "mode_buttons", []):
            mode.setChecked(mode.text() == ("تحرير" if on else "عرض"))
        self._say(t("shell.dashboards.edit_on" if on else "shell.dashboards.edit_off"))
        return on

    def edit_mode(self) -> bool:
        """Whether the screen is in edit mode."""
        return getattr(self, "_editing", False)

    def save_bookmark(self, name: str) -> str:
        """Remember the filters as a named view and say so in the status bar."""
        if not self._built:
            self._build()
        self._bookmark = name
        self._say(t("shell.dashboards.bookmark_saved", name=name))
        return name

    def bookmark(self) -> str:
        """The view saved last, if any."""
        return getattr(self, "_bookmark", "")

    def export_current(self) -> str:
        """Write what the screen shows to a CSV file and hand back its path."""
        if not self._built:
            self._build()
        name = f"dashboards-export-{os.getpid()}-{self._scratch}.csv"
        target = scratch_folder("export", keep=True) / name
        rows = [("النوع", "الحالة", "الوصف", "التاريخ")]
        rows.extend(ALERTS)
        lines = [";".join(cell.replace(";", ",") for cell in row) for row in rows]
        target.write_text("\n".join(lines) + "\n", encoding="utf-8")
        self._say(t("shell.dashboards.export_done", path=str(target)))
        return str(target)

    def _say(self, text: str) -> None:
        """Put one Arabic sentence in the status bar, if it exists yet."""
        if self.status is not None:
            self.status.setText(text)

    def _properties_panel(self) -> QWidget:
        panel = QFrame()
        panel.setObjectName("Card")
        panel.setFixedWidth(PANEL_WIDTH)
        panel.setMaximumWidth(PANEL_WIDTH)
        column = QVBoxLayout(panel)
        column.setContentsMargins(10, 8, 10, 8)
        column.setSpacing(6)
        title = QLabel("خصائص العنصر", panel)
        title.setObjectName("CardTitle")
        column.addWidget(title)
        self.fields = {}
        for label, items in (
            ("المصدر", self._source_choices()),
            ("المقياس", ("صافي المبلغ", "إجمالي القيمة")),
            ("العملية", ("مجموع", "متوسط", "عدد", "أقصى")),
            ("البُعد", ("اسم الحساب", "المركز", "الفترة")),
            ("التجميع", ("شهري", "ربع", "سنوي")),
            ("الرسم", ("أعمدة", "خط", "مساحي", "دائري")),
        ):
            caption = QLabel(label, panel)
            caption.setObjectName("fieldLabel")
            caption.setMinimumWidth(0)
            column.addWidget(caption)
            box = QComboBox(panel)
            box.setObjectName("Combo")
            box.addItems(items)
            box.setMinimumWidth(0)
            box.setSizeAdjustPolicy(
                QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
            )
            box.setMinimumContentsLength(6)
            box.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            box.setFixedHeight(TABLE_ROW_HEIGHT)
            column.addWidget(box)
            self.fields[label] = box
        column.addStretch(1)
        save = QPushButton("حفظ التصميم", panel)
        save.setProperty("kind", "primary")
        save.setObjectName("Primary")
        save.setMinimumHeight(28)
        copy = QPushButton("حفظ كنسخة", panel)
        copy.setProperty("kind", "ghost")
        copy.setObjectName("Ghost")
        copy.setMinimumHeight(28)
        column.addWidget(save)
        column.addWidget(copy)
        return panel

    def _status_bar(self) -> QWidget:
        bar = QFrame()
        bar.setObjectName("StatusBar")
        bar.setFixedHeight(STATUS_BAR_HEIGHT)
        row = QHBoxLayout(bar)
        row.setContentsMargins(10, 0, 10, 0)
        row.setSpacing(10)
        self.status = QLabel(t("shell.dashboards.edit_on"), bar)
        self.status.setObjectName("StatusReady")
        row.addWidget(self.status)
        row.addStretch(1)
        # Figures about the open table (its row count, how long a filter took)
        # used to sit here as text. They read as the reader's own numbers, so
        # the bar carries only the engine stack and the build's real version.
        for text in (
            "DuckDB · Polars · Parquet",
            "—",
            "—",
            f"RTL · WCAG AA · الإصدار {__version__}",
        ):
            row.addWidget(QLabel(text, bar))
        return bar

    # ---------- data ----------
    def _donut_spec(self) -> ChartSpec:
        """The expense split: one slice per group, the whole in the middle."""
        mode = self._mode()
        return ChartSpec(
            chart_id="dash-donut",
            title_ar="توزيع المصروفات",
            title_en="Expense split",
            mark=MarkType.DONUT,
            theme=Theme(
                palette_id="omni_dark" if mode == "dark" else "omni_light",
                dark_mode=mode == "dark",
                direction="rtl",
            ),
            data=DataRef(
                dataset_id="dataset:dashboards",
                dataset_hash="0" * 64,
                row_count=len(SLICES),
                columns=["group", "amount"],
            ),
            encoding={
                Channel.COLOR: FieldRef(field="group", dtype="text"),
                Channel.SIZE: FieldRef(field="amount", dtype="money"),
            },
            axes=[],
            integrity=Integrity(plotted_row_count=len(SLICES), source_row_count=len(SLICES)),
            created_at=datetime.now(UTC),
            provenance_node_id="node-dash",
        )

    def _spec(
        self, mark: MarkType, title: str, x: str, y: str, *, x_title: str, y_title: str
    ) -> ChartSpec:
        """One chart spec; the axis titles are the words a reader sees, not field names."""
        mode = self._mode()
        return ChartSpec(
            chart_id=f"dash-{mark.value}",
            title_ar=title,
            title_en=title,
            mark=mark,
            theme=Theme(
                palette_id="omni_dark" if mode == "dark" else "omni_light",
                dark_mode=mode == "dark",
                direction="rtl",
            ),
            data=DataRef(
                dataset_id="dataset:dashboards",
                dataset_hash="0" * 64,
                row_count=8,
                columns=[x, y],
            ),
            encoding={
                Channel.X: FieldRef(field=x, dtype="text"),
                Channel.Y: FieldRef(field=y, dtype="money"),
            },
            axes=[
                Axis(channel=Channel.X, title_ar=x_title, title_en=x_title),
                Axis(channel=Channel.Y, title_ar=y_title, title_en=y_title),
            ],
            integrity=Integrity(plotted_row_count=8, source_row_count=8),
            created_at=datetime.now(UTC),
            provenance_node_id="node-dash",
        )

    def refresh(self, draw: bool = True) -> int:
        """Fill the screen from a table behind it, or say there is none yet.

        The screen keeps no figure of its own: with nothing behind it every card
        reads «—» and every chart says there is no data. A number the screen
        invented would be read as the reader's own books, and a wrong figure is
        worse than a blank one. ``draw`` stays so a theme switch can ask for the
        cards without repainting three charts.
        """
        self._build()
        self._show_not_connected(draw=draw)
        return 0

    def _show_not_connected(self, *, draw: bool = True) -> None:
        """Every card a dash, every chart a sentence, and the state says why."""
        for card in self.kpis:
            card.set_value("—", "", "flat")
        if draw:
            for label in (self.bars, self.trend, self.donut):
                if label is not None:
                    label.setText(t("shell.dashboard.no_data"))
            self._drawn = False
        if self.alerts is not None:
            self.alerts.setRowCount(0)
        self.set_state(STATE_EMPTY)
        self.state_label.setText(t("shell.dashboard.open_project_first"))
        self._say(t("shell.dashboard.open_project_first"))

    def _source_choices(self) -> tuple[str, ...]:
        """The source line of the properties panel: the open table, or nothing."""
        source = getattr(self._model, "source", None)
        return (str(source),) if source else ("—",)

    def _draw(
        self, label: _ChartLabel, spec: ChartSpec, rows: list[dict[str, Any]], name: str
    ) -> None:
        """Render one chart to a file and show it, keeping the design's renderer."""
        try:
            result = render(
                spec,
                rows,
                self._folder / f"{name}-{self._scratch}.png",
                size=(5.2, 2.4),
                dpi=110,
                style=_style(self._mode()),
            )
        except Exception as error:  # a chart that cannot draw says so, once
            label.setText(f"تعذّر رسم العنصر: {error}")
            return
        if not label.set_image(result.path):
            label.setText("لا نتائج للفلتر الحالي")

    def _mode(self) -> str:
        """The mode the application shows now; the window owns that choice."""
        return b_theme.current_mode() or self._theme

    def set_theme(self, mode: str) -> None:
        """Repaint the charts for the other mode, and only when it really changed.

        The theme is applied to every widget on every switch, so redrawing three
        charts when the mode is already the current one cost a test run minutes.
        """
        if mode == self._theme:
            return
        self._theme = mode
        if self._built:
            self.refresh()
