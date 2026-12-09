"""Painting a build's identity: its accent, its reading direction, its marks.

:mod:`omni.branding` decides what a build is and refuses an identity that cannot
be read; this module is where that decision reaches the screen. The accent is
appended to the stylesheet the tokens produced, the layout direction follows the
language, and an icon whose meaning is a direction is flipped rather than
redrawn.

Nothing here computes contrast or decides which icons mirror: those answers come
from :mod:`omni.branding`, so the rules stay testable without a screen.
"""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QIcon, QPixmap, QTransform
from PySide6.QtWidgets import QApplication

from omni.branding import BrandConfig, readable_on, rtl, validate_brand
from omni.branding import catalog as catalog_module

__all__ = ["BRAND_QSS", "apply_brand", "brand_stylesheet", "mirror_pixmap", "mirrored_icon"]

#: The rules a build's accent replaces, and nothing else.
BRAND_QSS = """
QPushButton[kind="primary"] {{ background: {accent}; color: {on_accent}; }}
QPushButton[kind="primary"]:hover {{ background: {accent_hover}; }}
QPushButton[kind="secondary"]:hover {{ border-color: {accent}; }}
QPushButton[kind="ghost"] {{ color: {accent}; }}
QPushButton:focus {{ border: 2px solid {accent}; }}
QProgressBar::chunk {{ background: {accent}; }}
QLabel[role="accent"] {{ color: {accent}; }}
"""

#: How much darker the hover state of an accent is, as a fraction of each channel.
HOVER_DARKEN = 0.15


def _darken(colour: str) -> str:
    """The same hue, a little darker, for a hover state."""
    text = colour.lstrip("#")
    channels = [int(text[index : index + 2], 16) for index in (0, 2, 4)]
    darker = [max(0, round(channel * (1 - HOVER_DARKEN))) for channel in channels]
    return "#" + "".join(f"{channel:02X}" for channel in darker)


def brand_stylesheet(brand: BrandConfig) -> str:
    """The accent rules for one build, with text that can be read on it."""
    return BRAND_QSS.format(
        accent=brand.accent,
        accent_hover=_darken(brand.accent),
        on_accent=readable_on(brand.accent),
    )


def apply_brand(app: QApplication, brand: BrandConfig) -> str:
    """Give the running application a build's name, language and accent."""
    validate_brand(brand)
    catalog_module.set_locale(brand.locale)
    catalog_module.set_overrides(brand.strings)
    app.setApplicationName(brand.name)
    reading = (
        Qt.LayoutDirection.RightToLeft
        if rtl.is_rtl(brand.locale)
        else Qt.LayoutDirection.LeftToRight
    )
    app.setLayoutDirection(reading)
    app.setStyleSheet(app.styleSheet() + brand_stylesheet(brand))
    return brand.accent


def mirror_pixmap(pixmap: QPixmap) -> QPixmap:
    """The same picture, flipped left to right."""
    return pixmap.transformed(QTransform().scale(-1, 1))


def mirrored_icon(icon: QIcon, name: str, locale: str) -> QIcon:
    """The icon a right-to-left build draws for this name.

    A mark with no direction in it (a disk, a magnifier) is handed back as it
    came; a directional one is flipped at every size it carries.
    """
    if rtl.mirror_icon_name(name, locale) == name:
        return icon
    flipped = QIcon()
    sizes = icon.availableSizes() or [QSize(16, 16)]
    for size in sizes:
        flipped.addPixmap(mirror_pixmap(icon.pixmap(size)))
    return flipped
