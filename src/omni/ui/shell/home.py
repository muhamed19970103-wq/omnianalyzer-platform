"""The screen you land on: what this project holds and what to do next."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QGridLayout, QLabel, QWidget

from omni.branding.catalog import t
from omni.ui.components.badges import Badge
from omni.ui.components.buttons import Button
from omni.ui.components.cards import Card
from omni.ui.components.data_table import Column, DataTable
from omni.ui.components.states import EmptyState
from omni.ui.shell.b_shell import KpiStrip
from omni.ui.tokens import load_tokens

#: عدد الصفوف اللي المعاينة بتوريها: قد اللي يشوف منه القارئ شكل البيانات
#: من غير ما يفتح شاشة البيانات.
PREVIEW_ROWS = 8

QUICK_ACTIONS = (
    ("open", t("shell.common.open_file"), "primary"),
    ("import", t("shell.home.import_data"), "secondary"),
    ("template", t("shell.home.from_template"), "secondary"),
    ("demo", t("shell.home.try_samples"), "ghost"),
)


class HomeScreen(QWidget):
    """A greeting, quick actions, the project's facts and a teaching empty state."""

    action_chosen = Signal(str)
    sample_chosen = Signal(str)

    def __init__(  # noqa: PLR0915 - one screen built from one set of arguments
        self,
        dataset_label: str,
        theme_name: str = "light",
        parent: QWidget | None = None,
        samples: list[dict[str, Any]] | None = None,
    ) -> None:
        """Build the home screen for one project."""
        super().__init__(parent)
        self.setObjectName("homeScreen")
        self.theme_name = theme_name
        self._tokens = load_tokens(theme_name)
        self.dataset_label = dataset_label
        self.buttons: dict[str, Button] = {}

        self.title = QLabel(t("shell.home.product_name"), self)
        self.title.setObjectName("type-headline")
        self.subtitle = QLabel(t("shell.home.tagline"), self)
        self.subtitle.setObjectName("muted")

        grid = QGridLayout(self)
        grid.setContentsMargins(
            self._tokens.space["lg"],
            self._tokens.space["lg"],
            self._tokens.space["lg"],
            self._tokens.space["lg"],
        )
        grid.setSpacing(self._tokens.space["md"])
        self.kpi = KpiStrip(self)
        grid.addWidget(self.kpi, 0, 0, 1, 2)
        grid.addWidget(self.title, 1, 0, 1, 2)
        grid.addWidget(self.subtitle, 2, 0, 1, 2)

        quick = Card(t("shell.home.start_here"), theme_name)
        for role, text, kind in QUICK_ACTIONS:
            button = Button(text, kind=kind, parent=quick)
            button.clicked.connect(lambda _checked=False, role=role: self.action_chosen.emit(role))
            quick.add(button)
            self.buttons[role] = button
        grid.addWidget(quick, 3, 0)

        self.project = Card(t("shell.home.current_project"), theme_name)
        self.project_name = QLabel(dataset_label, self.project)
        self.project_name.setObjectName("type-title")
        self.project_state = Badge(t("shell.common.ready"), tone="success", parent=self.project)
        self.project.add(self.project_name)
        self.project.add(self.project_state)
        grid.addWidget(self.project, 3, 1)

        self.samples_card = Card(t("shell.home.sample_projects"), theme_name)
        self.sample_buttons: dict[str, Button] = {}
        for sample in samples or []:
            sample_id = str(sample.get("id", ""))
            button = Button(
                str(sample.get("name", "")),
                kind="ghost",
                size="sm",
                parent=self.samples_card,
            )
            button.setToolTip(str(sample.get("description", "")))
            button.clicked.connect(
                lambda _checked=False, chosen=sample_id: self.sample_chosen.emit(chosen)
            )
            self.samples_card.add(button)
            self.sample_buttons[sample_id] = button
        self.samples_card.setVisible(bool(self.sample_buttons))
        grid.addWidget(self.samples_card, 4, 1)

        self.empty = EmptyState(
            t("shell.home.empty_title"),
            t("shell.home.empty_body"),
            t("shell.common.open_file"),
            theme_name=theme_name,
            parent=self,
        )
        if self.empty.action is not None:
            self.empty.action.clicked.connect(lambda: self.action_chosen.emit("open"))
        grid.addWidget(self.empty, 5, 0, 1, 2)
        # تحت الكروت كان بيقعد فراغ لآخر الشاشة. المعاينة بتملا المكان بصفوف
        # حقيقية من الجدول المفتوح: مساحة الشاشة كلها بتشتغل، ومفيش حاجة
        # مزخرفة بتتملا بيها.
        self._has_preview = False
        self.preview_card = Card(t("shell.home.preview"), theme_name, stretch=False)
        self.preview_table = DataTable(
            columns=(),
            rows=(),
            mode=theme_name,
            page_size=PREVIEW_ROWS,
            parent=self.preview_card,
        )
        self.preview_card.add(self.preview_table)
        self.preview_card.setVisible(False)
        grid.addWidget(self.preview_card, 6, 0, 1, 2)
        grid.setRowStretch(3, 0)
        grid.setRowStretch(4, 0)
        # المساحة الزيادة بتروح لصف واحد بس: الحالة الفاضية لو مفيش مشروع،
        # والمعاينة لو فيه. لو الاتنين خدوا stretch الفراغ بيتقسم بينهم.
        grid.setRowStretch(5, 1)
        grid.setRowStretch(6, 0)
        self._grid = grid
        grid.setAlignment(self.title, Qt.AlignmentFlag.AlignRight)

    def set_preview(
        self, columns: list[str], rows: list[tuple[Any, ...]], numeric: set[str] | None = None
    ) -> int:
        """أول صفوف الجدول المفتوح: أعمدة حقيقية وصفوف حقيقية، مش صورة."""
        numbers = numeric or set()
        built = [
            Column(
                key=name,
                title=name,
                kind="number" if name in numbers else "text",
                align="end" if name in numbers else "start",
            )
            for name in columns
        ]
        # الصفوف القديمة بتتشال الأول: set_columns بيعيد رسم الصفوف اللي عندها
        # على الأعمدة الجديدة، فصف قديم بأعمدة أقل بيرمي استثناء.
        self.preview_table.set_rows([])
        self.preview_table.set_columns(built)
        self.preview_table.set_rows(rows)
        self._has_preview = bool(built) and bool(rows)
        self.preview_card.setVisible(self._has_preview and not self.empty.isVisible())
        return len(rows) if self._has_preview else 0

    def set_project_state(self, text: str, tone: str = "success") -> None:
        """Say what the open project is doing right now."""
        self.project_state.setText(text)
        self.project_state.setProperty("tone", tone)
        self.project_state.style().unpolish(self.project_state)
        self.project_state.style().polish(self.project_state)

    def show_empty(self, visible: bool) -> None:
        """Show the teaching empty state, or hide it once a project is open."""
        self.empty.setVisible(visible)
        self.project.setVisible(not visible)
        self.preview_card.setVisible(self._has_preview and not visible)
        self._grid.setRowStretch(5, 1 if visible else 0)
        self._grid.setRowStretch(6, 0 if visible else 1)
