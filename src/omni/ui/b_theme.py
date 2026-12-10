"""The design-B theme: one stylesheet file per mode, both from one token file.

Every colour, size, radius and font the interface uses lives in
``assets/theme/tokens.json``. The two ``.qss`` files beside it are generated
from that file, and the whole application is painted by applying one of them:
switching mode is ``setStyleSheet`` with the other file, so no widget is rebuilt
and the window does not restart. The Cairo and Tajawal fonts ship in the same
package directory, so nothing is fetched at run time.
"""

from __future__ import annotations

import json
import logging
import os
import re
import time
from functools import lru_cache
from pathlib import Path
from typing import Any

from PySide6.QtCore import QSettings
from PySide6.QtGui import QColor, QFont, QFontDatabase, QFontInfo, QPalette
from PySide6.QtWidgets import QApplication, QGraphicsDropShadowEffect, QWidget

from omni.ui.components.qss import component_stylesheet
from omni.ui.fonts import register_fonts as register_bundled_fonts
from omni.ui.theme import dark_theme, light_theme

__all__ = [
    "MODES",
    "THEME_DIR",
    "apply",
    "chrome_qss",
    "current_mode",
    "font_fallbacks",
    "font_files",
    "mode_name_ar",
    "palette",
    "profile_line",
    "qss",
    "register_fonts",
    "set_mode",
    "sheet_families",
    "switch_profile",
    "toggle",
    "tokens",
    "without_font_families",
]

THEME_DIR = Path(__file__).with_name("assets") / "theme"
FONT_DIR = THEME_DIR / "assets" / "fonts"
MODES = ("light", "dark")

_SETTINGS_ORGANISATION = "OmniAnalyzer"
_SETTINGS_APPLICATION = "ui"
_THEME_KEY = "theme"

_LOGGER = logging.getLogger(__name__)

_fonts_loaded: list[str] = []


@lru_cache(maxsize=1)
def tokens() -> dict[str, Any]:
    """The design-B token file: the single source of every colour and size."""
    data: dict[str, Any] = json.loads((THEME_DIR / "tokens.json").read_text(encoding="utf-8"))
    return data


def _check(mode: str) -> str:
    if mode not in MODES:
        raise ValueError(f"unknown mode {mode!r}; expected one of {', '.join(MODES)}")
    return mode


@lru_cache(maxsize=2)
def qss(mode: str) -> str:
    """The stylesheet of one mode, read from its own file."""
    return (THEME_DIR / f"omnianalyzer-b-{_check(mode)}.qss").read_text(encoding="utf-8")


def font_files() -> list[Path]:
    """Every bundled font file, in a stable order."""
    return sorted(FONT_DIR.glob("*.ttf"))


def register_fonts() -> list[str]:
    """Load Cairo and Tajawal into Qt once and return the families it saw."""
    if QApplication.instance() is None:  # Qt registers fonts per application
        return []
    if _fonts_loaded:
        return list(_fonts_loaded)
    families: list[str] = []
    for path in font_files():
        font_id = QFontDatabase.addApplicationFont(str(path))
        if font_id < 0:
            continue
        for family in QFontDatabase.applicationFontFamilies(font_id):
            if family not in families:
                families.append(family)
    _fonts_loaded[:] = families
    return list(families)


def timing_enabled() -> bool:
    """Whether the theme switch should report what it cost.

    The only machine where this number matters is the one where the window
    froze, and nobody can attach a profiler to it. One environment variable, one
    log line, and the next run on that machine answers the question.
    """
    return os.environ.get("OMNI_THEME_TIMING") == "1"


def _families_named_in(sheet: str) -> list[str]:
    """Every font family a sheet asks for, in the order it asks."""
    named: list[str] = []
    for match in re.finditer(r"font-family:\s*([^;}]+)", sheet):
        for name in re.findall(r'"([^"]+)"', match.group(1)):
            if name not in named:
                named.append(name)
    return named


def _missing_families(sheet: str) -> list[str]:
    """The families the sheet asks for that this machine cannot resolve.

    A family Qt cannot find is not free: every polish re-asks the font database,
    and a sheet that names a font the build does not ship pays that on every
    widget. This is the number that says whether the fonts were the cause.
    """
    available = set(QFontDatabase.families())
    return [name for name in _families_named_in(sheet) if name not in available]


def _restyle(app: QApplication, mode: str, profile: dict[str, Any] | None = None) -> float:
    """Tell every live widget the mode changed, without a full repolish each time.

    ``app.setStyleSheet`` already repolishes the whole tree once, so the loop
    here only has three jobs: clear a stale local sheet in dark mode, call a
    widget's own ``set_theme`` (a component that paints itself from the tokens),
    and repaint. Polishing each of the ~700 widgets by hand was the expensive
    part: every call re-evaluates the cascade, and on Windows one theme switch
    in the test suite did not finish inside three minutes. A widget that carries
    its own stylesheet is the only one whose polish the global change does not
    reach, so it keeps the explicit call.

    ``OMNI_THEME_TIMING=1`` reports the slowest widgets, because the only place
    that number can be measured is the machine where it is slow.
    """
    timing = timing_enabled()
    slowest: list[tuple[float, str]] = []
    theme_seconds = 0.0
    polish_seconds = 0.0
    repaint_seconds = 0.0
    polished = 0
    started = time.perf_counter()
    for widget in app.allWidgets():
        if mode == "dark" and widget.styleSheet():
            # A widget that painted itself kept the light colours it was built
            # with; the dark sheet and the palette are the only colour source now.
            widget.setStyleSheet("")
        setter = getattr(widget, "set_theme", None)
        if callable(setter):
            began = time.perf_counter()
            try:
                setter(mode)
            except Exception as error:  # a widget mid-teardown is not a reason to stop
                _LOGGER.warning("could not restyle %s: %s", type(widget).__name__, error)
                continue
            spent = time.perf_counter() - began
            theme_seconds += spent
            if timing:
                slowest.append((spent, type(widget).__name__))
        if widget.styleSheet():
            began = time.perf_counter()
            widget.style().unpolish(widget)
            widget.style().polish(widget)
            polish_seconds += time.perf_counter() - began
            polished += 1
        began = time.perf_counter()
        repaint(widget)
        repaint_seconds += time.perf_counter() - began
    total = time.perf_counter() - started
    if profile is not None:
        profile["restyle_set_theme_s"] = theme_seconds
        profile["restyle_polish_s"] = polish_seconds
        profile["restyle_repaint_s"] = repaint_seconds
        profile["restyle_polished"] = polished
    if timing:
        worst = sorted(slowest, reverse=True)[:10]
        detail = ", ".join(f"{name}={seconds * 1000:.0f}ms" for seconds, name in worst)
        _LOGGER.warning(
            "theme %s restyled in %.0f ms; slowest set_theme: %s", mode, total * 1000, detail
        )
    return total


def _report(  # noqa: PLR0917 - the caller passes the measurement in order
    mode: str,
    sheet: str,
    sheet_seconds: float,
    palette_seconds: float,
    loop_seconds: float,
    profile: dict[str, Any] | None = None,
) -> None:
    """One line with everything the freeze could have come from."""
    app = QApplication.instance()
    all_widgets = QApplication.allWidgets() if isinstance(app, QApplication) else []
    widgets = len(all_widgets)
    own_sheet = sum(1 for widget in all_widgets if widget.styleSheet())
    named = _families_named_in(sheet)
    missing = _missing_families(sheet)
    _LOGGER.warning(
        "theme %s timing: setStyleSheet %.0f ms, palette+font %.0f ms, restyle loop %.0f ms; "
        "widgets %d (own sheet %d, the only ones polished), families in sheet %d %s, missing %s",
        mode,
        sheet_seconds * 1000,
        palette_seconds * 1000,
        loop_seconds * 1000,
        widgets,
        own_sheet,
        len(named),
        named,
        missing or "none",
    )
    if profile is not None:
        _LOGGER.warning(
            "theme %s inside the loop: set_theme %.0f ms, polish %.0f ms over %d widgets, "
            "repaint %.0f ms; font database %.0f ms over %d families, lookups %d, unresolved %d",
            mode,
            profile.get("restyle_set_theme_s", 0.0) * 1000,
            profile.get("restyle_polish_s", 0.0) * 1000,
            profile.get("restyle_polished", 0),
            profile.get("restyle_repaint_s", 0.0) * 1000,
            profile.get("font_database_s", 0.0) * 1000,
            profile.get("font_families", 0),
            profile.get("font_lookups", 0),
            profile.get("font_unresolved", 0),
        )


def sheet_families(sheet: str) -> list[str]:
    """Every font family the sheet names, in the order it names them."""
    return _families_named_in(sheet)


def font_fallbacks(sheet: str) -> dict[str, str]:
    """What Qt actually resolves each family the sheet names to.

    A name that resolves to a different family is a substitution: Qt looked for
    the requested face, did not find it, and picked another. Every widget that
    carries such a name pays that lookup again on each restyle, which is one of
    the two ways a sheet becomes expensive on a machine that ships other fonts.
    """
    resolved: dict[str, str] = {}
    for name in _families_named_in(sheet):
        info = QFontInfo(QFont(name))
        resolved[name] = str(info.family())
    return resolved


def without_font_families(sheet: str) -> str:
    """The same sheet with every ``font-family`` declaration removed.

    Measuring the switch with this sheet and without it separates the two
    possible causes: a sheet that is expensive to parse and cascade, or a sheet
    whose font names cost a failed lookup on every widget.
    """
    return re.sub(r"font-family\s*:[^;}]*;?", "", sheet)


def switch_profile(app: QApplication, mode: str, *, screen: str | None = None) -> dict[str, Any]:
    """Switch to ``mode`` and report what each phase cost, plus the live counts.

    One switch answers three questions that a single number cannot: how much of
    the time is ``setStyleSheet`` itself, how much is the per-widget loop (and
    inside it, ``set_theme`` against ``polish`` against repaint), and how much
    the font database costs. The counts beside it say whether the cost grew
    because there are more objects or because the same objects got slower.
    """
    profile: dict[str, Any] = {}
    started = time.perf_counter()
    if screen is None:
        apply(app, mode, profile=profile)
    else:
        apply_design(app, mode, screen, profile=profile)
    profile["total_s"] = time.perf_counter() - started

    began = time.perf_counter()
    families = QFontDatabase.families()
    profile["font_database_s"] = time.perf_counter() - began
    profile["font_families"] = len(families)

    began = time.perf_counter()
    lookups = 0
    unresolved = 0
    for name in _families_named_in(str(app.styleSheet())):
        info = QFontInfo(QFont(name))
        lookups += 1
        if not info.exactMatch():
            unresolved += 1
    profile["font_lookup_s"] = time.perf_counter() - began
    profile["font_lookups"] = lookups
    profile["font_unresolved"] = unresolved

    widgets = app.allWidgets()
    profile["widgets"] = len(widgets)
    profile["top_level_windows"] = len(app.topLevelWidgets())
    profile["styles"] = len(
        {id(widget.style()) for widget in widgets if widget.style() is not None}
    )
    profile["effects"] = sum(1 for widget in widgets if widget.graphicsEffect() is not None)
    return profile


def profile_line(mode: str, profile: dict[str, Any]) -> str:
    """One readable line, so the number can be read out without a decoder."""
    return (
        f"theme {mode}: total {profile.get('total_s', 0.0) * 1000:.0f} ms | "
        f"setStyleSheet {profile.get('sheet_s', 0.0) * 1000:.0f} ms | "
        f"palette+font {profile.get('palette_s', 0.0) * 1000:.0f} ms | "
        f"loop {profile.get('restyle_s', 0.0) * 1000:.0f} ms "
        f"(set_theme {profile.get('restyle_set_theme_s', 0.0) * 1000:.0f} ms, "
        f"polish {profile.get('restyle_polish_s', 0.0) * 1000:.0f} ms over "
        f"{profile.get('restyle_polished', 0)} widgets, "
        f"repaint {profile.get('restyle_repaint_s', 0.0) * 1000:.0f} ms) | "
        f"font db {profile.get('font_database_s', 0.0) * 1000:.0f} ms for "
        f"{profile.get('font_families', 0)} families, "
        f"{profile.get('font_lookups', 0)} lookups / "
        f"{profile.get('font_unresolved', 0)} unresolved "
        f"{profile.get('font_lookup_s', 0.0) * 1000:.0f} ms | "
        f"widgets {profile.get('widgets', 0)}, windows {profile.get('top_level_windows', 0)}, "
        f"styles {profile.get('styles', 0)}, effects {profile.get('effects', 0)}"
    )


def repaint(widget: QWidget) -> None:
    """Ask a widget to repaint, through the base class.

    An item view (a tree, a table, a list) declares its own one-argument
    ``update(index)``. Older PySide6 releases resolve ``widget.update()`` to
    that overload and raise "takes exactly one argument (0 given)", which turned
    a theme switch into a crash on the user's machine while passing here. The
    base method called explicitly has one signature on every version.
    """
    try:
        QWidget.update(widget)
    except RuntimeError:  # the C++ object was already deleted under us
        return


SCREENS_DIR = THEME_DIR / "screens"


def screen_qss(mode: str, screen: str = "dashboards") -> str:
    """The designer's sheet for one screen, in one mode.

    Eighteen files ship in ``assets/theme/screens`` (nine screens, light and
    dark). Each is self-contained: a full base plus that screen's rules, with
    no imports and no variables, so loading one is a single ``setStyleSheet``.
    """
    path = SCREENS_DIR / f"{screen}-{_check(mode)}.qss"
    if not path.exists():
        raise ValueError(f"no design sheet for {screen} in {mode}")
    return path.read_text(encoding="utf-8")


def shell_qss(mode: str) -> str:
    """The bars the design sheet does not carry, painted from the tokens.

    Every size and colour here comes out of the token file, so the sheet holds
    no literal a designer would have to chase.
    """
    all_tokens = tokens()
    colours = all_tokens["color"][mode]
    radius = all_tokens["radius"]
    space = all_tokens["space"]
    titlebar = colours["bg_titlebar"]
    ink = colours["text_on_titlebar"]
    faint = colours["text_on_titlebar_faint"]
    hair = space["px"]
    small = space["1"]
    pad = space["3"]
    lg = radius["lg"]
    return f"""
QToolBar#stepBarRow {{ background: {titlebar}; border: 0; padding: 0; }}
QToolBar#stepBarRow QLabel {{ color: {ink}; background: transparent; }}
QToolBar#stepBarRow QToolButton {{ color: {faint}; background: transparent; border: 0; }}
QWidget#dashResizeHandle {{ background: {colours["bg_sidebar_deep"]};
    border: {hair}px solid {colours["accent_primary"]}; border-radius: {lg}px; }}
QFrame#ProjectBar {{ background: {titlebar}; border: 0; }}
QFrame#ProjectBar QLabel {{ color: {ink}; background: transparent; }}
QFrame#ProjectBar QLineEdit {{ background: {colours["bg_sidebar_deep"]}; color: {ink};
    border: {hair}px solid {colours["border_sidebar"]}; border-radius: {lg}px;
    padding: {hair}px {small * 2}px; }}
QFrame#Card QPushButton[kind="primary"] {{ background: {colours["accent_primary"]};
    color: {colours["text_on_accent"]}; border: {hair}px solid {colours["accent_primary"]};
    border-radius: {lg}px; padding: {small}px {pad}px; font-weight: 700; }}
QFrame#Card QPushButton[kind="primary"]:hover {{ background: {colours["accent_hover"]}; }}
QFrame#Card QPushButton[kind="ghost"] {{ background: transparent;
    border: {hair}px solid {colours["border_default"]}; color: {colours["text_secondary"]};
    border-radius: {lg}px; padding: {small}px {pad}px; }}
QTreeWidget#AccountTree {{ background: transparent; border: 0;
    color: {colours["text_sidebar_tree"]}; }}
QTreeWidget#AccountTree::item {{ background: transparent; padding: {small}px {small}px; }}
QTreeWidget#AccountTree::item:selected {{ background: rgba(255,255,255,0.10); }}
QLineEdit#SearchBox {{ background: {colours["bg_sidebar_deep"]}; color: {ink};
    border: {hair}px solid {colours["border_sidebar"]}; border-radius: {lg}px;
    padding: {hair}px {small * 2}px; }}
"""


def apply_design(
    app: QApplication,
    mode: str = "light",
    screen: str = "dashboards",
    *,
    profile: dict[str, Any] | None = None,
) -> str:
    """Paint the app from the design sheet alone, with no second colour source."""
    _check(mode)
    register_fonts()
    # The sheets ask for the IBM Plex faces; `register_fonts` above loads the
    # Cairo/Tajawal fallbacks. Both have to be in Qt's database before a sheet
    # that names them is set, or every polish pays a failed family lookup.
    register_bundled_fonts()
    sheet = screen_qss(mode, screen) + shell_qss(mode)
    began = time.perf_counter()
    app.setStyleSheet(sheet)
    painted = time.perf_counter()
    app.setPalette(palette(mode))
    app.setFont(QFont(str(tokens()["typography"]["family"]["primary"])))
    paletted = time.perf_counter()
    # The design sheet is a colour source too: a widget that draws itself from
    # the tokens has to hear the new mode, and current_mode() has to answer it.
    app.setProperty("theme_mode", mode)
    loop = _restyle(app, mode, profile)
    if profile is not None:
        profile["sheet_s"] = painted - began
        profile["palette_s"] = paletted - painted
        profile["restyle_s"] = loop
    if timing_enabled():
        _report(mode, sheet, painted - began, paletted - painted, loop, profile)
    return sheet


def apply(app: QApplication, mode: str = "light", *, profile: dict[str, Any] | None = None) -> str:
    """Paint the whole application in one mode, and remember the choice."""
    _check(mode)
    register_fonts()
    # The sheets ask for the IBM Plex faces; `register_fonts` above loads the
    # Cairo/Tajawal fallbacks. Both have to be in Qt's database before a sheet
    # that names them is set, or every polish pays a failed family lookup.
    register_bundled_fonts()
    # The component rules are appended after the design's own sheet: they style
    # the widgets this build already had by property, and without them those
    # widgets fall back to a flat default look.
    components = component_stylesheet(dark_theme() if mode == "dark" else light_theme())
    sheet = qss(mode) + chrome_qss(mode) + components
    began = time.perf_counter()
    app.setStyleSheet(sheet)
    painted = time.perf_counter()
    app.setPalette(palette(mode))
    app.setFont(QFont(str(tokens()["typography"]["family"]["primary"])))
    paletted = time.perf_counter()
    loop = _restyle(app, mode, profile)
    if profile is not None:
        profile["sheet_s"] = painted - began
        profile["palette_s"] = paletted - painted
        profile["restyle_s"] = loop
    if timing_enabled():
        _report(mode, sheet, painted - began, paletted - painted, loop, profile)
    app.setProperty("theme_mode", mode)
    QSettings(_SETTINGS_ORGANISATION, _SETTINGS_APPLICATION).setValue(_THEME_KEY, mode)
    return mode


def current_mode(app: QApplication | None = None) -> str:
    """The mode in force: what this run applied, else what the user last chose."""
    application = app if app is not None else QApplication.instance()
    if isinstance(application, QApplication):
        stored = application.property("theme_mode")
        if isinstance(stored, str) and stored in MODES:
            return stored
    value = QSettings(_SETTINGS_ORGANISATION, _SETTINGS_APPLICATION).value(_THEME_KEY, "light")
    text = str(value)
    return text if text in MODES else "light"


def set_mode(app: QApplication, mode: str) -> str:
    """Switch to a named mode without rebuilding any widget."""
    return apply(app, mode)


def toggle(app: QApplication | None = None) -> str:
    """Switch between light and dark and hand back the new mode."""
    application = app if app is not None else QApplication.instance()
    if not isinstance(application, QApplication):
        return "light"
    return apply(application, "dark" if current_mode(application) == "light" else "light")


def mode_name_ar(mode: str) -> str:
    """The Arabic name of a mode, as the token file spells it."""
    return str(tokens()["color"][_check(mode)].get("theme_ar", mode))


def chrome_qss(mode: str) -> str:
    """Rules for the shell's own parts, built from the same tokens.

    The two stylesheet files cover the widgets the design named; the side bar,
    the step bar and the KPI cards are this build's own object names, so their
    rules are generated here from the same token file rather than written by hand
    inside a widget.
    """
    c = tokens()["color"][_check(mode)]
    # every length in this sheet comes from the one pixel scale in the tokens
    z = {int(k): f"{v}px" for k, v in tokens()["metrics"]["px"].items()}
    size = tokens()["typography"]["size_px"]
    metrics = tokens()["metrics"]
    radius = tokens()["radius"]["sm"]
    return f"""
#sideNav {{ background: {c["bg_sidebar"]}; border-left: {z[1]} solid {c["border_sidebar"]}; }}
#navBrand {{ color: {c["text_onDark"]}; font-size: {size["md"]}px; font-weight: 700;
    padding: {z[12]} {z[12]} {z[8]} {z[12]}; }}
QPushButton#navItem {{ background: transparent; color: {c["nav_item"]}; border: {z[0]};
    text-align: right; padding: {z[6]} {z[14]}; font-size: {size["base"]}px; }}
QPushButton#navItem:hover {{ background: {c["nav_hover"]}; color: {c["text_onDark"]}; }}
QPushButton#navItem:checked {{ background: {c["nav_selected"]}; color: {c["text_onDark"]};
    font-weight: 600; }}
#navSection {{ color: {c["text_onDark_muted"]}; font-size: {size["caption"]}px;
    padding: {z[10]} {z[14]} {z[4]} {z[14]}; }}
QLineEdit#navSearch {{ background: {c["bg_sidebar_deep"]}; color: {c["text_onDark"]};
    border: {z[1]} solid {c["border_sidebar"]}; border-radius: {radius}px;
    padding: {z[4]} {z[8]}; margin: {z[0]} {z[10]}; font-size: {size["caption"]}px; }}
QTreeWidget#navTree {{ background: transparent; color: {c["nav_item"]}; border: {z[0]};
    font-size: {size["caption"]}px; }}
QTreeWidget#navTree::item:selected {{ background: {c["nav_hover"]}; color: {c["text_onDark"]}; }}
#navUser {{ color: {c["text_onDark_muted"]}; font-size: {size["caption"]}px;
    padding: {z[6]} {z[14]}; }}
QPushButton#navCollapse {{ background: {c["bg_sidebar_deep"]}; color: {c["nav_item"]};
    border: {z[0]}; padding: {z[3]} {z[0]}; font-size: {size["md"]}px; }}
QMenuBar {{ background: {c["bg_surface"]}; color: {c["text_secondary"]};
    border-bottom: {z[1]} solid {c["border_subtle"]}; padding: {z[2]} {z[8]};
    font-size: {size["caption"]}px; }}
QMenuBar::item {{ background: transparent; padding: {z[4]} {z[12]}; border-radius: {radius}px; }}
QMenuBar::item:selected {{ background: {c["accent_soft"]}; color: {c["accent_text"]}; }}
QLabel#emptyHint {{ color: {c["text_faint"]}; font-size: {size["caption"]}px;
    padding: {z[12]} {z[8]}; }}
#stepBar {{ background: {c["bg_surface"]}; border-bottom: {z[1]} solid {c["border_subtle"]}; }}
QLabel#stepLabel {{ color: {c["text_faint"]}; font-size: {size["caption"]}px;
    padding: {z[0]} {z[2]}; }}
QFrame#dashElementFrame {{ border: {z[0]}px solid transparent; border-radius: {z[3]}; }}
QFrame#dashElementFrame[selected="true"] {{ border: {z[2]} solid {c["accent_primary"]};
    border-radius: {z[3]}; }}
QLabel#stepLabel[state="current"] {{ color: {c["accent_text"]}; font-weight: 600; }}
QLabel#stepLabel[state="done"] {{ color: {c["success"]}; }}
QLabel#stepArrow {{ color: {c["border_default"]}; }}
QProgressBar#stepProgress {{ background: {c["accent_soft"]}; border: {z[0]}; border-radius: {z[3]};
    max-height: {z[8]}; }}
QToolBar#sideNavBar {{ background: {c["bg_sidebar"]}; border: {z[0]}; spacing: {z[0]}; }}
QLabel {{ color: {c["text_primary"]}; }}
QDockWidget {{ background: {c["bg_surface"]}; color: {c["text_primary"]}; }}
QDockWidget::title {{ background: {c["bg_table_header"]}; color: {c["text_header"]};
    padding: {z[3]} {z[8]}; }}
QTabWidget::pane {{ border: {z[1]} solid {c["border_default"]}; background: {c["bg_surface"]}; }}
QTabBar::tab {{ background: {c["bg_table_header"]}; color: {c["text_secondary"]};
    padding: {z[5]} {z[12]}; border: {z[1]} solid {c["border_default"]}; border-bottom: {z[0]};
    border-top-left-radius: {z[4]}; border-top-right-radius: {z[4]}; }}
QTabBar::tab:selected {{ background: {c["bg_surface"]}; color: {c["accent_text"]};
    font-weight: 600; }}
QFrame#card {{ background: {c["bg_surface"]}; border: {z[1]} solid {c["border_subtle"]};
    border-radius: {z[5]}; }}
QTableView {{ font-size: {size["caption"]}px; }}
QTreeView, QTableView, QListView {{ background: {c["bg_surface"]}; color: {c["text_primary"]};
    alternate-background-color: {c["bg_row_alt"]}; gridline-color: {c["border_row"]};
    selection-background-color: {c["bg_selected"]}; selection-color: {c["text_primary"]}; }}
QHeaderView::section {{ background: {c["bg_table_header"]}; color: {c["text_header"]};
    border: {z[0]}; border-left: {z[1]} solid {c["border_grid"]};
    border-bottom: {z[1]} solid {c["border_default"]}; padding: {z[2]} {z[6]}; }}
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QDateEdit {{
    background: {c["bg_surface"]}; color: {c["text_primary"]};
    border: {z[1]} solid {c["border_default"]}; border-radius: {z[4]}; padding: {z[3]} {z[6]};
    selection-background-color: {c["accent_primary"]}; }}
QPlainTextEdit, QTextEdit {{ background: {c["bg_surface"]}; color: {c["text_primary"]};
    border: {z[1]} solid {c["border_default"]}; }}
QToolBar {{ background: {c["bg_surface"]}; border: {z[0]}; }}
QStatusBar {{ background: {c["bg_surface"]}; color: {c["text_secondary"]};
    border-top: {z[1]} solid {c["border_subtle"]}; }}
QScrollArea {{ background: {c["bg_canvas"]}; border: {z[0]}; }}
QMenuBar {{ background: {c["bg_surface"]}; color: {c["text_primary"]}; }}
QMenu {{ background: {c["bg_surface"]}; color: {c["text_primary"]};
    border: {z[1]} solid {c["border_default"]}; }}
QPushButton {{ background: {c["bg_surface"]}; color: {c["text_primary"]};
    border: {z[1]} solid {c["border_default"]}; border-radius: {z[4]}; padding: {z[4]} {z[10]}; }}
QPushButton:hover {{ border-color: {c["accent_primary"]}; }}
QPushButton:default {{ background: {c["accent_primary"]}; color: {c["text_onDark"]};
    border-color: {c["accent_primary"]}; }}
QToolTip {{ background: {c["bg_surface"]}; color: {c["text_primary"]};
    border: {z[1]} solid {c["border_default"]}; }}
QMainWindow::separator {{ background: {c["border_subtle"]}; width: {z[1]}; height: {z[1]}; }}
QMainWindow {{ background: {c["bg_app"]}; }}
QScrollBar:vertical {{ background: {c["bg_canvas"]}; width: {z[12]}; margin: {z[0]}; }}
QScrollBar::handle:vertical {{ background: {c["scroll_handle"]}; border-radius: {z[5]};
    min-height: {z[24]}; }}
QScrollBar::handle:vertical:hover {{ background: {c["scroll_handle_hover"]}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: {z[0]}; width: {z[0]}; }}
QScrollBar:horizontal {{ background: {c["bg_canvas"]}; height: {z[12]}; margin: {z[0]}; }}
QScrollBar::handle:horizontal {{ background: {c["scroll_handle"]}; border-radius: {z[5]};
    min-width: {z[24]}; }}

QProgressBar#stepProgress::chunk {{ background: {c["accent_primary"]}; border-radius: {z[3]}; }}
#kpiCard {{ background: {c["bg_surface"]}; border: {z[1]} solid {c["border_subtle"]};
    border-radius: {radius}px; }}
#kpiTitle {{ color: {c["text_secondary"]}; font-size: {size["caption"]}px; }}
#kpiValue {{ color: {c["text_primary"]}; font-size: {size["kpi"]}px; font-weight: 700; }}
#kpiDelta {{ color: {c["text_faint"]}; font-size: {size["xs"]}px; }}
#kpiDelta[direction="up"] {{ color: {c["success"]}; }}
#kpiDelta[direction="down"] {{ color: {c["danger"]}; }}
#kpiStrip {{ min-height: {metrics["kpi_strip_height"]}px; }}

/* ---------- الشريط ---------- */
#ribbonBar {{ background: {c["bg_surface"]}; border: {z[0]};
    border-bottom: {z[1]} solid {c["border_default"]}; padding: {z[0]}; }}
#ribbonTabs {{ background: {c["bg_titlebar"]}; border: {z[0]}; }}
QPushButton#ribbonTab {{ background: transparent; color: {c["text_onDark_muted"]};
    border: {z[0]}; border-bottom: {z[2]} solid transparent; padding: {z[3]} {z[14]};
    font-size: {size["caption"]}px; }}
QPushButton#ribbonTab:hover {{ color: {c["text_onDark"]}; background: {c["nav_hover"]}; }}
QPushButton#ribbonTab:checked {{ color: {c["text_onDark"]}; background: {c["nav_selected"]};
    border-bottom: {z[2]} solid {c["accent_primary"]}; font-weight: 600; }}
#ribbonBody {{ background: {c["bg_surface"]}; }}
#ribbonGroup {{ background: transparent; border: {z[0]}; }}
#ribbonGroupLabel {{ color: {c["text_faint"]}; font-size: {size["xs"]}px; }}
#ribbonSeparator {{ background: {c["border_subtle"]}; }}
QToolButton#ribbonButton {{ background: transparent; color: {c["text_primary"]};
    border: {z[1]} solid transparent; border-radius: {radius}px; padding: {z[2]} {z[10]};
    font-size: {size["caption"]}px; }}
QToolButton#ribbonButton:hover {{ background: {c["accent_soft"]};
    border-color: {c["border_subtle"]}; color: {c["accent_text"]}; }}
QToolButton#ribbonButton:pressed {{ background: {c["accent_pressed_bg"]};
    border-color: {c["accent_primary"]}; }}

/* ---------- الجدول: الأعمدة المثبتة وصف الإجمالي ---------- */
#pinnedGrid {{ background: {c["bg_pinned"]}; border: {z[0]};
    border-left: {metrics["table"]["pinned_shadow_width"]}px solid {c["border_strong"]};
    gridline-color: {c["border_row"]}; }}
#pinnedGrid::item {{ background: {c["bg_pinned"]}; color: {c["text_primary"]};
    padding: {z[0]} {metrics["table"]["cell_padding_x"]}px; border: {z[0]};
    border-bottom: {z[1]} solid {c["border_row"]};
    border-left: {z[1]} solid {c["border_row"]}; }}
#pinnedGrid::item:selected {{ background: {c["bg_selected"]}; color: {c["text_primary"]}; }}
#totalRow {{ background: {c["bg_total_row"]}; border-top: {z[1]} solid {c["border_strong"]}; }}
QLabel#totalCell {{ background: transparent; color: {c["text_primary"]};
    font-size: {size["caption"]}px; font-weight: 700;
    padding: {z[0]} {metrics["table"]["cell_padding_x"]}px;
    border-left: {z[1]} solid {c["border_row"]}; }}
"""


#: Channels before the alpha in an rgba() colour.
_RGB_CHANNELS = 3
#: A shadow is offset x, offset y, blur and a colour.
_SHADOW_PARTS = 4


def _px(text: str) -> float:
    """A CSS length such as a single-pixel border as a number."""
    return float(text.removesuffix("px") or 0)


def _rgba(text: str) -> tuple[int, int, int, int]:
    """``rgba(16,35,66,0.05)`` as four channels, the alpha on Qt's 0-255 scale."""
    inner = text[text.index("(") + 1 : text.rindex(")")]
    bits = [bit.strip() for bit in inner.split(",")]
    red, green, blue = (int(float(bit)) for bit in bits[:_RGB_CHANNELS])
    alpha = float(bits[_RGB_CHANNELS]) if len(bits) > _RGB_CHANNELS else 1.0
    return red, green, blue, round(alpha * 255)


def shadow(level: str = "card") -> Any:
    """A drop shadow built from the design's shadow token.

    A stylesheet has no box-shadow, so the token's CSS string is read here and
    handed to a ``QGraphicsDropShadowEffect``: offset x, offset y, blur, colour.
    A level the file calls ``none`` gets no effect at all.
    """
    spec = str(tokens()["shadow"].get(level, "none")).strip()
    parts = spec.split()
    if spec == "none" or len(parts) < _SHADOW_PARTS:
        return None
    effect = QGraphicsDropShadowEffect()
    effect.setOffset(_px(parts[0]), _px(parts[1]))
    effect.setBlurRadius(_px(parts[2]))
    effect.setColor(QColor(*_rgba(" ".join(parts[3:]))))
    return effect


def palette(mode: str) -> QPalette:
    """The Qt palette of one mode, so a widget without a rule still follows it.

    The stylesheet only names the objects the design named; anything else would
    keep Qt's light default colours and turn into dark text on a dark surface, or
    the reverse. The palette closes that gap.
    """
    c = tokens()["color"][_check(mode)]
    roles = QPalette.ColorRole
    result = QPalette()
    pairs = (
        (roles.Window, c["bg_app"]),
        (roles.WindowText, c["text_primary"]),
        (roles.Base, c["bg_surface"]),
        (roles.AlternateBase, c["bg_row_alt"]),
        (roles.Text, c["text_primary"]),
        (roles.Button, c["bg_surface"]),
        (roles.ButtonText, c["text_primary"]),
        (roles.Highlight, c["accent_primary"]),
        (roles.HighlightedText, c["text_onDark"]),
        (roles.ToolTipBase, c["bg_surface"]),
        (roles.ToolTipText, c["text_primary"]),
        (roles.PlaceholderText, c["text_faint"]),
        (roles.Mid, c["border_default"]),
        (roles.Dark, c["border_strong"]),
    )
    for role, value in pairs:
        result.setColor(role, QColor(value))
    return result
