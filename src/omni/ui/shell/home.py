"""The screen you land on: what this project holds and what to do next."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QGridLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QSizePolicy,
    QWidget,
)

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


def _box(layout: QGridLayout, parent: QWidget) -> QWidget:
    """A widget that carries one grid, so a card body can hold a grid."""
    holder = QWidget(parent)
    holder.setLayout(layout)
    return holder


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

    def __init__(  # noqa: PLR0915 - the home screen wires its own cards in one place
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

        quick = Card(t("shell.home.start_here"), theme_name, header=True)
        # الأزرار الأربعة في شبكة ٢×٢: صفّ واحد طويل كان بيرفع ارتفاع الكارت
        # ويسب جنبه كارت المشروع قصير بفراغ كبير تحته.
        quick_grid = QGridLayout()
        quick_grid.setContentsMargins(0, 0, 0, 0)
        quick_grid.setSpacing(self._tokens.space["sm"])
        for index, (role, text, kind) in enumerate(QUICK_ACTIONS):
            button = Button(text, kind=kind, parent=quick)
            button.clicked.connect(lambda _checked=False, role=role: self.action_chosen.emit(role))
            quick_grid.addWidget(button, index // 2, index % 2)
            self.buttons[role] = button
        quick.add(_box(quick_grid, quick))
        # الكارت بيملا ارتفاع الصف زي كارت المشروع جنبه، مش يقف قصير ويسب فراغ.
        quick.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Expanding)
        grid.addWidget(quick, 3, 0)

        self.project = Card(t("shell.home.current_project"), theme_name, header=True)
        self.project_name = QLabel(dataset_label, self.project)
        self.project_name.setObjectName("type-title")
        self.project_state = Badge(t("shell.common.ready"), tone="success", parent=self.project)
        self.project.add(self.project_name)
        self.project.add(self.project_state)
        # الكارت بيقف على ارتفاع محتواه: تمديده لارتفاع كارت الأزرار كان
        # بيسيب جواه مستطيل فاضي كبير.
        grid.addWidget(self.project, 3, 1, Qt.AlignmentFlag.AlignTop)

        self.samples_card = Card(t("shell.home.sample_projects"), theme_name, header=True)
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
        grid.addWidget(self.samples_card, 4, 1, Qt.AlignmentFlag.AlignTop)

        # الحالة الفاضية بتقعد جوه قشرة كارت زي التصميم (بند A4): مربع أيقونة
        # بحدود متقطّعة، عنوان، سطرين، وتلميحات الكيبورد.
        self.empty_card = Card("", theme_name)
        self.empty = EmptyState(
            t("shell.home.empty_title"),
            t("shell.home.empty_body"),
            t("shell.common.open_file"),
            theme_name=theme_name,
            parent=self.empty_card,
            glyph="file",
            hints=(
                ("Ctrl+O", t("shell.home.hint.open")),
                ("Ctrl+I", t("shell.home.hint.import")),
            ),
        )
        if self.empty.action is not None:
            self.empty.action.clicked.connect(lambda: self.action_chosen.emit("open"))
        self.empty_card.add(self.empty)
        grid.addWidget(self.empty_card, 5, 0, 1, 2)
        # تحت الكروت كان بيقعد فراغ لآخر الشاشة. المعاينة بتملا المكان بصفوف
        # حقيقية من الجدول المفتوح: مساحة الشاشة كلها بتشتغل، ومفيش حاجة
        # مزخرفة بتتملا بيها.
        self._has_preview = False
        self.preview_card = Card(t("shell.home.preview"), theme_name, stretch=False, header=True)
        # أدوات الرأس: بحث بيصفّي الصفوف المحمّلة، وأعمدة بتخفي وتظهر. البحث
        # والفلترة الكاملة مكانها شاشة البيانات اللي فيها صف فلتر لكل عمود.
        self.preview_search = QLineEdit(self.preview_card)
        self.preview_search.setObjectName("previewSearch")
        self.preview_search.setPlaceholderText(t("shell.home.search_preview"))
        self.preview_search.setAccessibleName(t("shell.home.search_preview"))
        self.preview_search.setClearButtonEnabled(True)
        self.preview_search.setFixedHeight(20)
        self.preview_search.setFixedWidth(150)
        self.preview_search.textChanged.connect(self._filter_preview)
        self.preview_card.add_header_widget(self.preview_search)
        self.columns_button = Button(
            t("shell.home.columns"), kind="ghost", size="sm", parent=self.preview_card
        )
        self.columns_menu = QMenu(self.columns_button)
        self.columns_button.setMenu(self.columns_menu)
        self.preview_card.add_header_widget(self.columns_button)
        self._preview_columns: list[str] = []
        self._preview_rows: list[tuple[Any, ...]] = []
        self._column_actions: list[Any] = []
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
        self._preview_columns = list(columns)
        self._preview_rows = [tuple(row) for row in rows]
        self._rebuild_column_menu()
        self._filter_preview(self.preview_search.text())
        self._has_preview = bool(built) and bool(rows)
        self.preview_card.setVisible(self._has_preview and not self.empty.isVisible())
        return len(rows) if self._has_preview else 0

    def _rebuild_column_menu(self) -> int:
        """One checkable entry per preview column, all ticked."""
        self.columns_menu.clear()
        self._column_actions = []
        for index, name in enumerate(self._preview_columns):
            action = self.columns_menu.addAction(name)
            action.setCheckable(True)
            action.setChecked(True)
            action.toggled.connect(lambda checked, column=index: self._show_column(column, checked))
            self._column_actions.append(action)
        return len(self._column_actions)

    def _show_column(self, index: int, visible: bool) -> None:
        """Hide or show one preview column."""
        self.preview_table.view.setColumnHidden(index, not visible)

    def _filter_preview(self, query: str) -> int:
        """الصفوف اللي فيها الكلمة، أو كل الصفوف لو البحث فاضي."""
        needle = (query or "").strip().lower()
        if not self._preview_rows:
            return 0
        if not needle:
            shown = list(self._preview_rows)
        else:
            shown = [
                row
                for row in self._preview_rows
                if any(needle in str(cell).lower() for cell in row)
            ]
        self.preview_table.set_rows(shown)
        return len(shown)

    def set_project_state(self, text: str, tone: str = "success") -> None:
        """Say what the open project is doing right now."""
        self.project_state.setText(text)
        self.project_state.setProperty("tone", tone)
        self.project_state.style().unpolish(self.project_state)
        self.project_state.style().polish(self.project_state)

    def show_empty(self, visible: bool) -> None:
        """Show the teaching empty state, or hide it once a project is open."""
        self.empty_card.setVisible(visible)
        self.empty.setVisible(visible)
        self.project.setVisible(not visible)
        self.preview_card.setVisible(self._has_preview and not visible)
        self._grid.setRowStretch(5, 1 if visible else 0)
        self._grid.setRowStretch(6, 0 if visible else 1)
