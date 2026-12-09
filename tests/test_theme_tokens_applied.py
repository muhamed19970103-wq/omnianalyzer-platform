"""The painted colours come from the token file, not from a hand-written literal."""

from __future__ import annotations

from omni.ui import b_theme


def test_the_sidebar_keeps_the_design_gradient_from_the_tokens() -> None:
    """The bar is a two-stop gradient, and both stops are token values."""
    colours = b_theme.tokens()["color"]
    for mode in ("light", "dark"):
        sheet = b_theme.screen_qss(mode, "dashboards")
        top = colours[mode]["bg_sidebar_top"]
        bottom = colours[mode]["bg_sidebar_bottom"]
        assert "QWidget#Sidebar" in sheet
        assert top in sheet
        assert bottom in sheet
        assert "qlineargradient" in sheet


def test_the_top_bar_is_the_titlebar_token() -> None:
    """The steps strip and the project bar carry the titlebar colour."""
    colours = b_theme.tokens()["color"]
    for mode in ("light", "dark"):
        sheet = b_theme.shell_qss(mode)
        titlebar = colours[mode]["bg_titlebar"]
        assert f"QFrame#ProjectBar {{ background: {titlebar};" in sheet
        assert f"QToolBar#stepBarRow {{ background: {titlebar};" in sheet


def test_the_design_tokens_carry_the_titlebar_key() -> None:
    """The key that was missing from the file, kept where a reader can see it."""
    colours = b_theme.tokens()["color"]
    assert colours["light"]["bg_titlebar"] == "#07192B"
    assert colours["dark"]["bg_titlebar"] == "#07192B"
    assert colours["light"]["bg_sidebar_mid"] == "#0C243E"
    assert colours["dark"]["bg_sidebar_mid"] == "#0B2136"
