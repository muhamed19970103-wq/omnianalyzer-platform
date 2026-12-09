"""One search box over the project: columns, saved items and rows."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QLineEdit, QListWidget, QListWidgetItem, QVBoxLayout, QWidget

from omni.branding.catalog import t
from omni.ui.tokens import load_tokens

Hit = tuple[str, str, str]


class GlobalSearch(QWidget):
    """Filters whatever the window hands it and announces the chosen hit."""

    hit_chosen = Signal(str, str)

    def __init__(
        self,
        provider: Callable[[], list[Hit]],
        theme_name: str = "light",
        parent: QWidget | None = None,
    ) -> None:
        """Build the box and remember where the hits come from."""
        super().__init__(parent)
        self.setObjectName("globalSearch")
        self.theme_name = theme_name
        self._tokens = load_tokens(theme_name)
        self._provider = provider
        self._hits: list[Hit] = []
        self.field = QLineEdit(self)
        self.field.setPlaceholderText(t("shell.search.placeholder"))
        self.field.textChanged.connect(self.set_query)
        self.field.returnPressed.connect(self.choose_first)
        self.results = QListWidget(self)
        self.results.itemActivated.connect(lambda _item: self.choose_first())
        self.results.hide()
        self.field.setMaximumWidth(360)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(self._tokens.space["xs"])
        layout.addWidget(self.field)
        layout.addWidget(self.results, 1)

    @property
    def hits(self) -> list[Hit]:
        """The hits the last query matched."""
        return list(self._hits)

    def set_query(self, text: str) -> list[Hit]:
        """Match the typed text against the labels the provider hands over."""
        needle = text.strip().lower()
        self.results.clear()
        if not needle:
            self._hits = []
            return []
        self._hits = [
            hit for hit in self._provider() if needle in hit[1].lower() or needle in hit[2].lower()
        ]
        for kind, label, detail in self._hits:
            item = QListWidgetItem(f"{label} — {detail}  [{kind}]")
            item.setData(Qt.ItemDataRole.UserRole, (kind, label))
            self.results.addItem(item)
        self.results.setVisible(bool(self._hits))
        if self._hits:
            self.results.setCurrentRow(0)
        return self.hits

    def choose_first(self) -> Hit | None:
        """Announce the highlighted hit."""
        row = self.results.currentRow()
        if row < 0 or row >= len(self._hits):
            return None
        kind, label, detail = self._hits[row]
        self.hit_chosen.emit(kind, label)
        return (kind, label, detail)
