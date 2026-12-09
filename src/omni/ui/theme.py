"""One theme, two modes, and a right-to-left reading order throughout."""

from __future__ import annotations

from dataclasses import dataclass

from omni.ui.tokens import load_tokens
from omni.viz.palettes import contrast_ratio

__all__ = [
    "ARABIC_FAMILIES",
    "Theme",
    "contrast_report",
    "dark_theme",
    "high_contrast_theme",
    "highlight_colour",
    "light_theme",
    "stylesheet",
]

ARABIC_FAMILIES = load_tokens("light").font["families"]


@dataclass(frozen=True)
class Theme:
    """The colours and metrics a screen is painted with."""

    name: str
    background: str
    surface: str
    foreground: str
    muted: str
    accent: str
    accent_text: str
    border: str
    grid_alternate: str
    selection: str

    @property
    def is_dark(self) -> bool:
        """Whether the theme paints a dark surface."""
        return self.name == "dark"


def _theme_from_tokens(name: str) -> Theme:
    """Build a theme from its token file, so no colour lives in code."""
    colors = load_tokens(name).resolved
    return Theme(
        name=name,
        background=colors["background"],
        surface=colors["surface"],
        foreground=colors["foreground"],
        muted=colors["muted"],
        accent=colors["accent"],
        accent_text=colors["accent_text"],
        border=colors["border"],
        grid_alternate=colors["grid_alternate"],
        selection=colors["selection"],
    )


def light_theme() -> Theme:
    """The default light theme."""
    return _theme_from_tokens("light")


def dark_theme() -> Theme:
    """The dark theme, same accents and the same contrast rules."""
    return _theme_from_tokens("dark")


def high_contrast_theme() -> Theme:
    """A theme for readers who need maximum separation, WCAG AAA where it can."""
    return _theme_from_tokens("high_contrast")


def highlight_colour(theme_name: str = "light") -> str:
    """The colour that marks one value on a chart, taken from the tokens."""
    return load_tokens(theme_name).resolved["highlight"]


def contrast_report(theme: Theme) -> dict[str, float]:
    """Every pairing a reader has to read, as a WCAG ratio."""
    return {
        "foreground_on_background": contrast_ratio(theme.foreground, theme.background),
        "foreground_on_surface": contrast_ratio(theme.foreground, theme.surface),
        "muted_on_background": contrast_ratio(theme.muted, theme.background),
        "accent_on_background": contrast_ratio(theme.accent, theme.background),
        "accent_text_on_background": contrast_ratio(theme.accent_text, theme.background),
        "selection_on_foreground": contrast_ratio(theme.selection, theme.foreground),
    }


def stylesheet(theme: Theme) -> str:
    """A Qt stylesheet for one theme, with the Arabic face first.

    Every size and colour comes from the token files; the text is byte-identical
    to the stylesheet the app shipped before tokens existed.
    """
    tokens = load_tokens(theme.name)
    body = tokens.type["body"]["size"]
    headline = tokens.type["headline"]["size"]
    sm = tokens.space["sm"]
    md = tokens.space["md"]
    lg = tokens.space["lg"]
    header_x = tokens.space["header_x"]
    radius_sm = tokens.radius["sm"]
    radius_md = tokens.radius["md"]
    bar = tokens.size["scrollbar"]
    bar_min = tokens.size["scrollbar_min"]
    return f"""
    * {{
        font-family: {ARABIC_FAMILIES};
        font-size: {body}px;
        color: {theme.foreground};
    }}
    QMainWindow, QWidget {{ background: {theme.background}; }}
    QDockWidget {{ font-weight: 600; }}
    QDockWidget::title {{
        background: {theme.surface};
        border: 1px solid {theme.border};
        padding: {md}px {lg}px;
    }}
    QTreeWidget, QListWidget, QTableView, QPlainTextEdit {{
        background: {theme.background};
        alternate-background-color: {theme.grid_alternate};
        border: 1px solid {theme.border};
        selection-background-color: {theme.selection};
        selection-color: {theme.foreground};
        gridline-color: {theme.border};
    }}
    QScrollBar:vertical {{
        background: {theme.surface};
        width: {bar}px;
        margin: 0px;
    }}
    QScrollBar:horizontal {{
        background: {theme.surface};
        height: {bar}px;
        margin: 0px;
    }}
    QScrollBar::handle:vertical, QScrollBar::handle:horizontal {{
        background: {theme.border};
        border-radius: {radius_md}px;
        min-height: {bar_min}px;
        min-width: {bar_min}px;
    }}
    QScrollBar::handle:vertical:hover, QScrollBar::handle:horizontal:hover {{
        background: {theme.muted};
    }}
    QScrollBar::add-line, QScrollBar::sub-line {{
        width: 0px;
        height: 0px;
        border: none;
        background: none;
    }}
    QScrollBar::add-page, QScrollBar::sub-page {{ background: none; }}
    QHeaderView::section {{
        background: {theme.surface};
        border: 0px;
        border-bottom: 1px solid {theme.border};
        padding: {sm}px {header_x}px;
        font-weight: 600;
    }}
    QToolBar {{
        background: {theme.surface};
        border-bottom: 1px solid {theme.border};
        spacing: {md}px;
    }}
    QToolButton {{ padding: {sm}px {lg}px; border-radius: {radius_sm}px; }}
    QToolButton:hover {{ background: {theme.selection}; }}
    QStatusBar {{ background: {theme.surface}; color: {theme.muted}; }}
    QLabel#muted {{ color: {theme.muted}; }}
    QLabel#headline {{ font-size: {headline}px; font-weight: 700; }}
    """
