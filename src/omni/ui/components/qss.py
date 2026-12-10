"""The component half of the stylesheet.

Kept apart from ``omni.ui.theme.stylesheet`` so the shell's own stylesheet
stays byte-identical to what shipped before tokens existed. ``apply_theme``
adds this block after it.
"""

from __future__ import annotations

from omni.ui.theme import Theme
from omni.ui.tokens import DesignTokens, load_tokens


def _paint(tokens: DesignTokens) -> str:
    """Component rules for one set of tokens."""
    c = tokens.resolved
    control = tokens.size["control"]
    control_sm = tokens.size["control_sm"]
    radius = tokens.radius["md"]
    radius_sm = tokens.radius["sm"]
    pill = tokens.radius["pill"]
    sm = tokens.space["sm"]
    md = tokens.space["md"]
    lg = tokens.space["lg"]
    caption = tokens.type["caption"]["size"]
    headline = tokens.type["headline"]["size"]
    title_size = tokens.type["title"]["size"]
    body_size = tokens.type["body"]["size"]
    return f"""
QPushButton[kind="primary"] {{
    background: {c["accent"]};
    color: {c["on_accent"]};
    border: 0px;
    border-radius: {radius_sm}px;
    padding: 0px {md}px;
    min-height: {control}px;
}}
QPushButton[kind="primary"]:hover {{ background: {c["highlight"]}; }}
QPushButton[kind="primary"]:disabled {{ background: {c["border"]}; color: {c["muted"]}; }}
QPushButton[kind="secondary"] {{
    background: {c["surface"]};
    color: {c["foreground"]};
    border: 1px solid {c["border"]};
    border-radius: {radius_sm}px;
    padding: 0px {md}px;
    min-height: {control}px;
}}
QPushButton[kind="secondary"]:hover {{ border-color: {c["accent"]}; }}
QPushButton[kind="ghost"] {{
    background: transparent;
    color: {c["accent"]};
    border: 0px;
    padding: 0px {sm}px;
    min-height: {control}px;
}}
QPushButton[kind="ghost"]:hover {{ color: {c["highlight"]}; }}
QPushButton[kind="danger"] {{
    background: {c["danger_bg"]};
    color: {c["danger"]};
    border: 1px solid {c["danger"]};
    border-radius: {radius_sm}px;
    padding: 0px {md}px;
    min-height: {control}px;
}}
QPushButton[size="sm"] {{ min-height: {control_sm}px; }}
QPushButton:focus {{ outline: none; border: 2px solid {c["accent"]}; }}

QFrame#card {{
    background: {c["surface"]};
    border: 1px solid {c["border"]};
    border-radius: {radius}px;
}}
QLabel#cardTitle {{ color: {c["foreground"]}; font-weight: 600; }}
QLabel#fieldLabel, QLabel#SourceCaption {{ color: {c["muted"]}; font-size: {caption}px; }}
QLabel#fieldError {{ color: {c["danger"]}; font-size: {caption}px; }}
QLineEdit[invalid="true"] {{ border: 1px solid {c["danger"]}; }}

QLabel#badge {{
    border-radius: {pill}px;
    padding: 2px {sm}px;
    font-size: {caption}px;
    background: {c["surface"]};
    color: {c["muted"]};
}}
QLabel#badge[tone="success"] {{ background: {c["success_bg"]}; color: {c["success"]}; }}
QLabel#badge[tone="warning"] {{ background: {c["warning_bg"]}; color: {c["warning"]}; }}
QLabel#badge[tone="danger"] {{ background: {c["danger_bg"]}; color: {c["danger"]}; }}
QLabel#badge[tone="info"] {{ background: {c["info_bg"]}; color: {c["info"]}; }}

QFrame#alert {{
    border: 1px solid {c["border"]};
    border-radius: {radius_sm}px;
    background: {c["surface"]};
}}
QFrame#alert[tone="success"] {{ background: {c["success_bg"]}; border-color: {c["success"]}; }}
QFrame#alert[tone="warning"] {{ background: {c["warning_bg"]}; border-color: {c["warning"]}; }}
QFrame#alert[tone="danger"] {{ background: {c["danger_bg"]}; border-color: {c["danger"]}; }}
QFrame#alert[tone="info"] {{ background: {c["info_bg"]}; border-color: {c["info"]}; }}

QWidget#emptyState {{ background: transparent; }}
QLabel#emptyTitle {{ color: {c["foreground"]}; font-weight: 600; }}
QFrame#skeletonBar {{
    background: {c["grid_alternate"]};
    border: 1px solid {c["border"]};
    border-radius: {radius_sm}px;
}}
QLabel#type-headline {{
    font-size: {headline}px;
    font-weight: 600;
    color: {c["foreground"]};
}}
QLabel#type-title {{ font-size: {title_size}px; color: {c["foreground"]}; }}
QLabel#type-body {{ font-size: {body_size}px; color: {c["foreground"]}; }}
QLabel#type-caption {{ font-size: {caption}px; color: {c["muted"]}; }}
QWidget#styleGallery {{ background: {c["background"]}; padding: {lg}px; }}
"""


def component_stylesheet(theme: Theme) -> str:
    """The rules the component library paints itself with."""
    return _paint(load_tokens(theme.name))
