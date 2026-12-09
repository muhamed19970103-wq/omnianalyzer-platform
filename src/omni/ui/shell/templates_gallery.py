"""The template gallery: ready-made dashboards, one set per persona.

The gallery receives plain dictionaries, never the library itself: the
interface draws what it is handed, so ``omni.ui`` keeps its imports to
``omni.viz`` and ``omni.lineage``.
"""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QComboBox, QGridLayout, QLabel, QScrollArea, QVBoxLayout, QWidget

from omni.branding.catalog import t
from omni.ui.components.badges import Badge
from omni.ui.components.buttons import Button
from omni.ui.components.cards import Card
from omni.ui.tokens import load_tokens

ALL_PERSONAS = t("shell.templates.all_personas")
COLUMNS = 2


class TemplateGallery(QWidget):
    """Persona filter plus one card per template, each with a use button."""

    template_chosen = Signal(dict)

    def __init__(
        self,
        templates: list[dict[str, Any]],
        theme_name: str = "light",
        parent: QWidget | None = None,
    ) -> None:
        """Build the filter and the cards for the templates handed over."""
        super().__init__(parent)
        self.setObjectName("templateGallery")
        self.theme_name = theme_name
        self._tokens = load_tokens(theme_name)
        self._templates = list(templates)
        self.cards: dict[str, Card] = {}
        self.buttons: dict[str, Button] = {}

        self.heading = QLabel(t("shell.templates.title"), self)
        self.heading.setObjectName("type-title")
        self.hint = QLabel(t("shell.templates.subtitle"), self)
        self.hint.setObjectName("muted")
        self.persona_filter = QComboBox(self)
        self.persona_filter.addItem(ALL_PERSONAS)
        for persona in self.persona_names():
            self.persona_filter.addItem(persona)
        self.persona_filter.currentTextChanged.connect(self.apply_filter)

        self.grid_host = QWidget(self)
        self.grid = QGridLayout(self.grid_host)
        self.grid.setSpacing(self._tokens.space["md"])
        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setWidget(self.grid_host)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(
            self._tokens.space["lg"],
            self._tokens.space["lg"],
            self._tokens.space["lg"],
            self._tokens.space["lg"],
        )
        layout.setSpacing(self._tokens.space["sm"])
        layout.addWidget(self.heading)
        layout.addWidget(self.hint)
        layout.addWidget(self.persona_filter)
        layout.addWidget(scroll, 1)
        self._build_cards()

    def persona_names(self) -> list[str]:
        """Every persona present in the templates, in first-seen order."""
        seen: list[str] = []
        for template in self._templates:
            persona = str(template.get("persona", ""))
            if persona and persona not in seen:
                seen.append(persona)
        return seen

    def _build_cards(self) -> None:
        """One card per template, laid out two to a row."""
        for position, template in enumerate(self._templates):
            card = Card(str(template.get("name", "")), self.theme_name, self.grid_host)
            description = QLabel(str(template.get("description", "")), card)
            description.setObjectName("muted")
            description.setWordWrap(True)
            card.add(description)
            card.add(Badge(str(template.get("persona", "")), tone="info", parent=card))
            button = Button(t("shell.templates.use"), kind="primary", size="sm", parent=card)
            button.clicked.connect(
                lambda _checked=False, template=template: self.choose(str(template.get("id")))
            )
            card.add(button)
            self.grid.addWidget(card, position // COLUMNS, position % COLUMNS)
            self.cards[str(template.get("id"))] = card
            self.buttons[str(template.get("id"))] = button
        self.grid.setRowStretch(self.grid.rowCount(), 1)

    def apply_filter(self, persona: str) -> list[str]:
        """Show only the chosen persona's templates and say which stayed."""
        visible: list[str] = []
        for template in self._templates:
            template_id = str(template.get("id"))
            keep = persona in ("", ALL_PERSONAS) or str(template.get("persona")) == persona
            self.cards[template_id].setVisible(keep)
            if keep:
                visible.append(template_id)
        return visible

    def choose(self, template_id: str) -> dict[str, Any] | None:
        """Announce one template by id."""
        for template in self._templates:
            if str(template.get("id")) == template_id:
                self.template_chosen.emit(template)
                return template
        return None

    def visible_ids(self) -> list[str]:
        """The templates currently on screen."""
        return [key for key, card in self.cards.items() if not card.isHidden()]
