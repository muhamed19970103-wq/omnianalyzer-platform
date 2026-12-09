"""Inputs: a labelled text field, a labelled select, and a switch."""

from __future__ import annotations

from PySide6.QtWidgets import QCheckBox, QComboBox, QLabel, QLineEdit, QVBoxLayout, QWidget

from omni.ui.components.base import TokenWidget


class Field(TokenWidget):
    """A label, a line edit and an error line that only shows when set."""

    def __init__(
        self,
        label: str,
        placeholder: str = "",
        theme_name: str = "light",
        parent: QWidget | None = None,
    ) -> None:
        """Build the label, the edit and the hidden error line."""
        super().__init__(theme_name, parent)
        self.label = QLabel(label, self)
        self.label.setObjectName("fieldLabel")
        self.edit = QLineEdit(self)
        self.edit.setPlaceholderText(placeholder)
        self.edit.setAccessibleName(label)
        self.error = QLabel("", self)
        self.error.setObjectName("fieldError")
        self.error.hide()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(self.tokens.space["xs"])
        layout.addWidget(self.label)
        layout.addWidget(self.edit)
        layout.addWidget(self.error)

    def set_error(self, message: str) -> None:
        """Show a validation message, or clear it with an empty string."""
        self.error.setText(message)
        self.error.setVisible(bool(message))
        self.edit.setProperty("invalid", bool(message))
        self.edit.setAccessibleDescription(message)

    @property
    def text(self) -> str:
        """What the user typed."""
        return self.edit.text()


class SelectField(TokenWidget):
    """A label and a drop-down list."""

    def __init__(
        self,
        label: str,
        options: list[str],
        theme_name: str = "light",
        parent: QWidget | None = None,
    ) -> None:
        """Build the label and fill the list with the options."""
        super().__init__(theme_name, parent)
        self.label = QLabel(label, self)
        self.label.setObjectName("fieldLabel")
        self.combo = QComboBox(self)
        self.combo.addItems(options)
        self.combo.setAccessibleName(label)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(self.tokens.space["xs"])
        layout.addWidget(self.label)
        layout.addWidget(self.combo)

    @property
    def value(self) -> str:
        """The chosen option."""
        return self.combo.currentText()


class Switch(QCheckBox):
    """An on/off switch for one setting."""

    def __init__(self, text: str, checked: bool = False, parent: QWidget | None = None) -> None:
        """Set the label and the starting state."""
        super().__init__(text, parent)
        self.setObjectName("switch")
        self.setChecked(checked)
        self.setAccessibleName(text)
