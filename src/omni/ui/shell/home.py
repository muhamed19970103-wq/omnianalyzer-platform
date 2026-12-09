"""The screen you land on: what this project holds and what to do next."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QGridLayout, QLabel, QWidget

from omni.branding.catalog import t
from omni.ui.components.badges import Badge
from omni.ui.components.buttons import Button
from omni.ui.components.cards import Card
from omni.ui.components.states import EmptyState
from omni.ui.shell.b_shell import KpiStrip
from omni.ui.tokens import load_tokens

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

    def __init__(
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
        grid.setRowStretch(3, 0)
        grid.setRowStretch(4, 0)
        grid.setRowStretch(5, 1)
        grid.setAlignment(self.title, Qt.AlignmentFlag.AlignRight)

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
