"""Shared behaviour for the component library."""

from __future__ import annotations

from PySide6.QtWidgets import QFrame, QWidget

from omni.ui.tokens import DesignTokens, load_tokens

TONES = ("neutral", "success", "warning", "danger", "info")
KINDS = ("primary", "secondary", "ghost", "danger")


class TokenWidget(QWidget):
    """A widget that knows the theme it is painted with."""

    def __init__(self, theme_name: str = "light", parent: QWidget | None = None) -> None:
        """Remember the theme name and load its tokens."""
        super().__init__(parent)
        self.theme_name = theme_name
        self._tokens: DesignTokens = load_tokens(theme_name)

    @property
    def tokens(self) -> DesignTokens:
        """The tokens of this widget's theme."""
        return self._tokens

    def set_theme(self, theme_name: str) -> None:
        """Repaint with another theme's tokens."""
        self.theme_name = theme_name
        self._tokens = load_tokens(theme_name)
        self.setStyleSheet(self.styleSheet())


class TokenFrame(QFrame):
    """A framed surface that knows the theme it is painted with."""

    def __init__(self, theme_name: str = "light", parent: QWidget | None = None) -> None:
        """Remember the theme name and load its tokens."""
        super().__init__(parent)
        self.theme_name = theme_name
        self._tokens: DesignTokens = load_tokens(theme_name)

    @property
    def tokens(self) -> DesignTokens:
        """The tokens of this frame's theme."""
        return self._tokens

    def set_theme(self, theme_name: str) -> None:
        """Repaint with another theme's tokens."""
        self.theme_name = theme_name
        self._tokens = load_tokens(theme_name)


def check_tone(tone: str) -> str:
    """Refuse a tone the design system does not have."""
    if tone not in TONES:
        raise ValueError(f"unknown tone {tone!r}; expected one of {', '.join(TONES)}")
    return tone


def check_kind(kind: str) -> str:
    """Refuse a button kind the design system does not have."""
    if kind not in KINDS:
        raise ValueError(f"unknown kind {kind!r}; expected one of {', '.join(KINDS)}")
    return kind
