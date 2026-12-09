"""A short guided tour that names the parts of the screen, one at a time."""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget

from omni.branding.catalog import t
from omni.ui.components.buttons import Button
from omni.ui.tokens import load_tokens


@dataclass(frozen=True)
class TourStep:
    """One stop: which part of the window, and what it is for."""

    role: str
    title: str
    text: str


STEPS: tuple[TourStep, ...] = (
    TourStep("home", t("shell.tour.home_title"), t("shell.tour.home_body")),
    TourStep("search", t("shell.tour.search_title"), t("shell.tour.search_body")),
    TourStep("palette", t("shell.common.command_palette"), t("shell.tour.palette_body")),
    TourStep("jobs", t("shell.common.jobs_center"), t("shell.tour.jobs_body")),
    TourStep(
        "notifications", t("shell.tour.notifications_title"), t("shell.tour.notifications_body")
    ),
)


class GuidedTour(QWidget):
    """A caption card that walks the user through the screen's parts."""

    step_changed = Signal(str)
    finished = Signal()

    def __init__(self, theme_name: str = "light", parent: QWidget | None = None) -> None:
        """Start at the first stop."""
        super().__init__(parent)
        self.setObjectName("guidedTour")
        self.theme_name = theme_name
        self._tokens = load_tokens(theme_name)
        self.index = 0
        self.title = QLabel("", self)
        self.title.setObjectName("type-title")
        self.body = QLabel("", self)
        self.body.setObjectName("muted")
        self.body.setWordWrap(True)
        self.counter = QLabel("", self)
        self.counter.setObjectName("muted")
        self.next_button = Button(t("shell.common.next"), kind="primary", size="sm", parent=self)
        self.next_button.clicked.connect(self.next_step)
        self.skip_button = Button(t("shell.tour.skip"), kind="ghost", size="sm", parent=self)
        self.skip_button.clicked.connect(self.finish)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(
            self._tokens.space["md"],
            self._tokens.space["md"],
            self._tokens.space["md"],
            self._tokens.space["md"],
        )
        layout.setSpacing(self._tokens.space["xs"])
        layout.addWidget(self.title)
        layout.addWidget(self.body)
        layout.addWidget(self.counter)
        layout.addWidget(self.next_button)
        layout.addWidget(self.skip_button)
        self.resize(360, 220)
        self._refresh()

    @property
    def step(self) -> TourStep:
        """The stop on screen."""
        return STEPS[self.index]

    def _refresh(self) -> None:
        """Paint the current stop."""
        step = self.step
        self.title.setText(step.title)
        self.body.setText(step.text)
        self.counter.setText(t("shell.tour.step_of", step=self.index + 1, total=len(STEPS)))
        label = t("shell.common.done") if self.index == len(STEPS) - 1 else t("shell.common.next")
        self.next_button.setText(label)
        self.step_changed.emit(step.role)

    def next_step(self) -> str:
        """Move on, or finish after the last stop."""
        if self.index >= len(STEPS) - 1:
            self.finish()
            return self.step.role
        self.index += 1
        self._refresh()
        return self.step.role

    def back(self) -> str:
        """Go one stop back, stopping at the first."""
        if self.index > 0:
            self.index -= 1
            self._refresh()
        return self.step.role

    def finish(self) -> None:
        """Close the tour and say so."""
        self.hide()
        self.finished.emit()
