"""Shadows from the design's tokens: a stylesheet cannot draw one, so a widget does."""

from __future__ import annotations

import os

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QGraphicsDropShadowEffect

from omni.ui import b_theme
from omni.ui.app import create_app
from omni.ui.shell.b_shell import KpiCard


@pytest.fixture(scope="module", autouse=True)
def app():
    """One application for the whole module."""
    return create_app([])


def test_the_card_shadow_comes_from_the_token() -> None:
    """Offset, blur and colour are read from `shadow.card`, not typed into a widget."""
    assert b_theme.tokens()["shadow"]["card"] == "0 1px 2px rgba(16,35,66,0.05)"
    effect = b_theme.shadow("card")
    assert isinstance(effect, QGraphicsDropShadowEffect)
    assert (effect.offset().x(), effect.offset().y()) == (0, 1)
    assert effect.blurRadius() == 2
    assert effect.color().name() == "#102342"
    assert effect.color().alpha() == round(0.05 * 255)


def test_a_level_that_is_none_draws_nothing() -> None:
    """`shadow.none` means no effect at all, not a transparent one."""
    assert b_theme.shadow("none") is None
    assert b_theme.shadow("no-such-level") is None


def test_a_kpi_card_carries_the_card_shadow() -> None:
    """The card on the home screen is drawn with it."""
    card = KpiCard("صافي الربح")
    try:
        effect = card.graphicsEffect()
        assert isinstance(effect, QGraphicsDropShadowEffect)
        assert effect.blurRadius() == b_theme.shadow("card").blurRadius()
    finally:
        card.close()
