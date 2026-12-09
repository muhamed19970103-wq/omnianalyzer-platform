"""The base every component in this library is built on.

A component reads its mode from the window it lives in and rebuilds its own
sheet from :mod:`omni.ui.components.design` when the mode changes, so switching
to dark repaints the whole library without rebuilding a single widget. The
stylesheet each component sets covers only the object names it owns.
"""

from __future__ import annotations

from PySide6.QtWidgets import QFrame, QWidget

from omni.ui.components import design

__all__ = ["ThemedFrame", "ThemedWidget", "sheet_rule"]


def sheet_rule(name: str, declarations: dict[str, str]) -> str:
    """One stylesheet rule, so no component writes a stylesheet by hand."""
    body = " ".join(f"{key}: {value};" for key, value in declarations.items())
    return f"{name} {{ {body} }}"


class _Themed:
    """The mode a component is painted in, and the hook that repaints it."""

    def _start(self, mode: str) -> None:
        self._mode = design.check_mode(mode)

    @property
    def mode(self) -> str:
        """Which of the design's two modes this component is painted in."""
        return self._mode

    def set_theme(self, mode: str) -> None:
        """Repaint with another mode's tokens."""
        self._mode = design.check_mode(mode)
        restyle = getattr(self, "restyle", None)
        if callable(restyle):
            restyle()


class ThemedWidget(_Themed, QWidget):
    """A widget that knows its mode and repaints itself when it changes."""

    def __init__(self, mode: str = "light", parent: QWidget | None = None) -> None:
        """Remember the mode and hand Qt the usual arguments."""
        QWidget.__init__(self, parent)
        self._start(mode)


class ThemedFrame(_Themed, QFrame):
    """A framed surface that knows its mode and repaints itself when it changes."""

    def __init__(self, mode: str = "light", parent: QWidget | None = None) -> None:
        """Remember the mode and hand Qt the usual arguments."""
        QFrame.__init__(self, parent)
        self._start(mode)
