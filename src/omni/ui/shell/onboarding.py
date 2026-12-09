"""The first five minutes: a short wizard that ends in an open project."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from omni.branding.catalog import t
from omni.ui.components.buttons import Button
from omni.ui.components.states import EmptyState
from omni.ui.tokens import load_tokens

WELCOME = t("shell.onboarding.welcome_step")
PERSONA = t("shell.onboarding.who_title")
PROJECT = t("shell.onboarding.step_project")
READY = t("shell.common.ready")
STEPS = (WELCOME, PERSONA, PROJECT, READY)


class OnboardingWizard(QWidget):
    """Four steps: welcome, persona, sample project, ready.

    It never loads anything itself: it collects the two choices and announces
    them, so the caller decides what opening a project means.
    """

    finished = Signal(str, str)

    def __init__(
        self,
        personas: list[str],
        projects: list[dict[str, Any]],
        theme_name: str = "light",
        parent: QWidget | None = None,
    ) -> None:
        """Build the four pages with the choices it was handed."""
        super().__init__(parent)
        self.setObjectName("onboardingWizard")
        self.theme_name = theme_name
        self._tokens = load_tokens(theme_name)
        self._projects = list(projects)
        self.persona: str | None = None
        self.project_id: str | None = None

        self.pages = QStackedWidget(self)
        self.pages.addWidget(
            EmptyState(
                t("shell.onboarding.welcome_title"),
                t("shell.onboarding.intro_body"),
                theme_name=theme_name,
                parent=self,
            )
        )
        persona_page = QWidget(self)
        persona_layout = QVBoxLayout(persona_page)
        persona_layout.addWidget(QLabel(t("shell.onboarding.persona_prompt"), persona_page))
        self.persona_list = QListWidget(persona_page)
        for persona in personas:
            self.persona_list.addItem(QListWidgetItem(persona))
        self.persona_list.itemClicked.connect(self._on_persona_clicked)
        persona_layout.addWidget(self.persona_list, 1)
        self.pages.addWidget(persona_page)

        project_page = QWidget(self)
        project_layout = QVBoxLayout(project_page)
        project_layout.addWidget(QLabel(t("shell.onboarding.project_prompt"), project_page))
        self.project_box = QComboBox(project_page)
        for project in self._projects:
            self.project_box.addItem(str(project.get("name")), str(project.get("id")))
        project_layout.addWidget(self.project_box)
        self.pages.addWidget(project_page)

        ready_page = QWidget(self)
        ready_layout = QVBoxLayout(ready_page)
        self.summary = QLabel("", ready_page)
        self.summary.setWordWrap(True)
        ready_layout.addWidget(self.summary)
        ready_layout.addStretch(1)
        self.pages.addWidget(ready_page)

        self.back_button = Button(t("shell.common.previous"), kind="ghost", size="sm", parent=self)
        self.back_button.clicked.connect(self.back)
        self.next_button = Button(t("shell.common.next"), kind="primary", parent=self)
        self.next_button.clicked.connect(self.next_step)
        self.step_label = QLabel("", self)
        self.step_label.setObjectName("muted")
        controls = QHBoxLayout()
        controls.addWidget(self.step_label, 1)
        controls.addWidget(self.back_button)
        controls.addWidget(self.next_button)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(
            self._tokens.space["lg"],
            self._tokens.space["lg"],
            self._tokens.space["lg"],
            self._tokens.space["lg"],
        )
        layout.addWidget(self.pages, 1)
        layout.addLayout(controls)
        self.pages.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self._refresh()

    @property
    def step_index(self) -> int:
        """Which step is on screen, counting from zero."""
        return self.pages.currentIndex()

    @property
    def step_name(self) -> str:
        """The name of the step on screen."""
        return STEPS[self.step_index]

    def _refresh(self) -> None:
        """Repaint the counter and the two buttons for this step."""
        self.step_label.setText(
            t(
                "shell.onboarding.step_of",
                step=self.step_index + 1,
                total=len(STEPS),
                title=self.step_name,
            )
        )
        self.back_button.setEnabled(self.step_index > 0)
        last = self.step_index == len(STEPS) - 1
        label = t("shell.onboarding.open_project") if last else t("shell.common.next")
        self.next_button.setText(label)
        if last:
            self.summary.setText(
                t(
                    "shell.onboarding.will_open",
                    project=self.project_box.currentText(),
                    persona=self.persona or t("shell.onboarding.unspecified"),
                )
            )

    def next_step(self) -> int:
        """Move one step forward, finishing on the last one."""
        if self.step_index == 1 and self.persona is None:
            return self.step_index
        if self.step_index >= len(STEPS) - 1:
            self.finished.emit(self.persona or "", str(self.project_box.currentData()))
            return self.step_index
        self.pages.setCurrentIndex(self.step_index + 1)
        self._refresh()
        return self.step_index

    def back(self) -> int:
        """Move one step back, stopping at the first."""
        if self.step_index > 0:
            self.pages.setCurrentIndex(self.step_index - 1)
            self._refresh()
        return self.step_index

    def _on_persona_clicked(self, item: QListWidgetItem) -> None:
        """Remember the persona the user picked."""
        self.persona = item.text()
        self._refresh()
