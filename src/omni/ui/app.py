"""Starting the desktop application: one theme, Arabic first, right to left."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from omni.branding import BrandConfig
from omni.ui import b_theme
from omni.ui.brand import apply_brand
from omni.ui.components.qss import component_stylesheet
from omni.ui.fonts import register_fonts
from omni.ui.theme import high_contrast_theme, stylesheet
from omni.ui.window import MainWindow

__all__ = ["apply_theme", "create_app", "main_window"]


def create_app(argv: list[str] | None = None) -> QApplication:
    """The application object, right-to-left, on whatever display it is given.

    It never chooses a display platform: forcing ``QT_QPA_PLATFORM=offscreen``
    here shipped a build that opened no window at all on Windows while its
    startup log said OMNI-STARTUP-OK, because the offscreen loop answers the
    mouse and reports a window title without painting one. A caller that has no
    display (a test, a screenshot script) sets the variable itself.
    """
    existing = QApplication.instance()
    app: QApplication = existing if isinstance(existing, QApplication) else QApplication(argv or [])
    app.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
    app.setApplicationName("OmniAnalyzer")
    register_fonts()
    return app


def apply_theme(app: QApplication, name: str = "light") -> str:
    """Paint every screen with one theme and hand back its name.

    Light and dark are the design-B stylesheets, applied whole from their own
    files; the high-contrast theme still comes from the generated token block.
    """
    if name in b_theme.MODES:
        return b_theme.apply(app, name)
    builders = {"high_contrast": high_contrast_theme}
    if name not in builders:
        raise ValueError(
            f"unknown theme {name!r}; expected one of {', '.join((*b_theme.MODES, *builders))}"
        )
    theme = builders[name]()
    app.setStyleSheet(stylesheet(theme) + component_stylesheet(theme))
    return theme.name


def main_window(
    model: Any,
    *,
    dataset_label: str,
    theme_name: str = "light",
    graph: Any = None,
    frame: Any = None,
    with_shell: bool = True,
    templates: list[dict[str, Any]] | None = None,
    previewer: Any = None,
    samples: list[dict[str, Any]] | None = None,
    brand: BrandConfig | None = None,
    demo: Any = None,
) -> MainWindow:
    """A window for one dataset, painted with the requested theme.

    A white-label build passes its identity as ``brand``: the language, the
    accent and the application name reach the screen before any widget is built,
    so every label is created in the build's own language.

    A demonstration passes its ``demo`` session, and the shell says so on every
    tab, so a screen shown to someone can never pass for their own data.
    """
    app = create_app()
    apply_theme(app, theme_name)
    if brand is not None:
        apply_brand(app, brand)
    window = MainWindow(
        model,
        dataset_label=dataset_label,
        theme_name=theme_name,
        graph=graph,
        frame=frame,
        with_shell=with_shell,
        templates=templates,
        previewer=previewer,
        samples=samples,
    )
    if demo is not None and window.shell is not None:
        window.shell.set_demo(demo)
    return window
