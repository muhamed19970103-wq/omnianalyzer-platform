"""A build's identity reaching the screen: name, direction, accent, marks."""

from __future__ import annotations

import inspect
import os

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap

from omni.branding import BrandConfig
from omni.branding import catalog as strings
from omni.ui.app import apply_theme, create_app, main_window
from omni.ui.brand import apply_brand, brand_stylesheet, mirror_pixmap, mirrored_icon
from omni.ui.shell import tour as tour_module


@pytest.fixture(scope="module")
def app():
    """One application for the whole module."""
    return create_app([])


@pytest.fixture(autouse=True)
def clean_state(app):
    """Every test starts from the product's own identity and language."""
    yield
    strings.set_locale(strings.DEFAULT_LOCALE)
    strings.set_overrides(None)
    app.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
    app.setStyleSheet("")
    app.setApplicationName("OmniAnalyzer")


def test_apply_brand_sets_the_name_and_the_reading_direction(app) -> None:
    """An English build reads left to right; an Arabic one right to left."""
    apply_brand(app, BrandConfig(name="Acme Analyzer", accent="#0B5FFF", locale="en"))
    assert app.applicationName() == "Acme Analyzer"
    assert app.layoutDirection() == Qt.LayoutDirection.LeftToRight
    apply_brand(app, BrandConfig(name="Acme Analyzer", accent="#0B5FFF", locale="ar"))
    assert app.layoutDirection() == Qt.LayoutDirection.RightToLeft


def test_apply_brand_appends_the_accent(app) -> None:
    """The accent reaches the stylesheet the tokens produced."""
    apply_theme(app, "light")
    before = len(app.styleSheet())
    apply_brand(app, BrandConfig(name="Acme", accent="#0B5FFF"))
    assert len(app.styleSheet()) > before
    assert "#0B5FFF" in app.styleSheet()


def test_brand_stylesheet_writes_readable_text_on_the_accent() -> None:
    """White on a dark accent, black on a pale one."""
    dark = brand_stylesheet(BrandConfig(accent="#0B5FFF"))
    pale = brand_stylesheet(BrandConfig(accent="#FFE066"))
    assert "color: #FFFFFF" in dark
    assert "color: #000000" in pale


def test_brand_stylesheet_keeps_the_hover_state_darker() -> None:
    """Hovering an accent button darkens it rather than recolouring it."""
    sheet = brand_stylesheet(BrandConfig(accent="#808080"))
    assert "#6D6D6D" in sheet


def test_mirror_pixmap_flips_the_pixels() -> None:
    """The left column becomes the right column."""
    pixmap = QPixmap(4, 2)
    pixmap.fill(QColor("#000000"))
    painter = QPainter(pixmap)
    painter.fillRect(0, 0, 2, 2, QColor("#FFFFFF"))
    painter.end()
    flipped = mirror_pixmap(pixmap)
    left = flipped.toImage().pixelColor(0, 0).name().upper()
    right = flipped.toImage().pixelColor(3, 0).name().upper()
    assert left == "#000000"
    assert right == "#FFFFFF"


def test_mirrored_icon_flips_a_directional_mark_only() -> None:
    """A back arrow flips in Arabic and stays put in English."""
    pixmap = QPixmap(8, 8)
    pixmap.fill(QColor("#FFFFFF"))
    icon = QIcon(pixmap)
    assert mirrored_icon(icon, "search", "ar") is icon
    flipped = mirrored_icon(icon, "back", "ar")
    assert flipped is not icon
    assert mirrored_icon(icon, "back", "en") is icon


def test_tour_counter_follows_the_build_language() -> None:
    """A composed label is one catalog template, not glued fragments."""
    total = len(tour_module.STEPS)
    strings.set_locale("en")
    assert tour_module.GuidedTour("light").counter.text() == f"Step 1 of {total}"
    strings.set_locale("ar")
    assert tour_module.GuidedTour("light").counter.text() == f"1 من {total}"


def test_main_window_takes_a_brand_as_an_optional_keyword() -> None:
    """The frozen signature keeps working: brand is optional and defaults to none."""
    parameter = inspect.signature(main_window).parameters["brand"]
    assert parameter.default is None
    assert parameter.kind is inspect.Parameter.KEYWORD_ONLY
