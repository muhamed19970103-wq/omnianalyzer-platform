"""The resize grip is painted from the theme's own palette, never from a constant.

The grip is the one control drawn by hand instead of by a sheet, so nothing else
keeps it honest: a colour written into the paint code leaves it painted the same
way after the window switches to dark. These tests read the pixels the grip
actually puts on screen and compare them with the palette of that mode.

The grip is small and drawn with antialiasing, so most of its pixels are blends
of the ink and the surface. The checks below read two pixels that are not blends
(the middle of the surface, and the end of the inner diagonal) and look for the
other mode's colours anywhere on the grip.
"""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication, QWidget

from omni.ui import b_theme, token_lint
from omni.ui.shell.dashboard import HANDLE_SIZE, ResizeHandle


def _app(mode: str) -> QApplication:
    """One application, wearing ``mode``, so the grip reads that mode's palette."""
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    b_theme.apply(app, mode)
    return app  # type: ignore[return-value]


def _painted(mode: str) -> list[list[str]]:
    """The grip's own pixels, as hex colours, when the window is in ``mode``."""
    _app(mode)
    target = QWidget()
    target.resize(400, 300)
    handle = ResizeHandle(target)
    handle.resize(HANDLE_SIZE, HANDLE_SIZE)
    image = handle.grab().toImage()
    return [
        [QColor(image.pixel(x, y)).name().upper() for x in range(image.width())]
        for y in range(image.height())
    ]


def _palette_colours(mode: str) -> tuple[str, str]:
    """The ink and the surface that mode's palette gives the grip."""
    palette = b_theme.palette(mode)
    ink = palette.color(QPalette.ColorRole.Highlight).name().upper()
    surface = palette.color(QPalette.ColorRole.Window).name().upper()
    return ink, surface


@pytest.mark.parametrize("mode", ["light", "dark"])
def test_the_grip_paints_the_ink_and_the_surface_of_its_own_mode(mode: str) -> None:
    """The surface fills the grip and the diagonal is drawn in the mode's ink."""
    ink, surface = _palette_colours(mode)
    pixels = _painted(mode)
    assert pixels[1][1] == surface
    assert pixels[HANDLE_SIZE - 3][HANDLE_SIZE - 3] == ink


@pytest.mark.parametrize("mode", ["light", "dark"])
def test_the_grip_never_paints_the_other_modes_colours(mode: str) -> None:
    """A grip painted from one fixed colour shows the other mode's tokens here."""
    other_ink, other_surface = _palette_colours("dark" if mode == "light" else "light")
    flat = {pixel for row in _painted(mode) for pixel in row}
    assert other_surface not in flat
    assert other_ink not in flat


def test_the_two_modes_paint_different_colours() -> None:
    """A grip that ignores the mode paints one set of colours for both."""
    assert _painted("light") != _painted("dark")


def test_the_grip_carries_no_colour_of_its_own() -> None:
    """No hex colour is written into the UI package's code, the grip included."""
    assert token_lint.find_hardcoded() == []
