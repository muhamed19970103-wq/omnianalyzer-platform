"""Chart styling fed from the design tokens.

The tokens are the only source of colour, the same way they are for the widget
stylesheets: a chart never carries a colour, a background or a number format of
its own. ``for_mode`` turns the token file into a :class:`ChartStyle` and
``register`` publishes both modes as palettes the renderer can name, so a test
can compare what the chart drew with what the tokens say.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from omni.format.numbers import number_text as _unified
from omni.viz import palettes

#: One palette id per mode, registered from the token file.
TOKEN_PALETTE = {"light": "omni_light", "dark": "omni_dark"}

#: Token keys that carry a series colour, in the order a chart consumes them.
#: Each entry lists fallbacks, because the shipped token file names the second
#: accent differently from the design hand-off.
SERIES_KEYS = (
    ("accent_primary",),
    ("accent_alt", "accent_hover"),
    ("success",),
    ("warning",),
    ("danger",),
    ("text_secondary",),
)


class StyleError(ValueError):
    """The token file does not carry what a chart needs."""


def _mode(tokens: Mapping[str, Any], mode: str) -> Mapping[str, str]:
    """The colour group for one mode, or a clear error naming what is missing."""
    group = tokens.get("color")
    if not isinstance(group, Mapping):
        raise StyleError("tokens carry no 'color' group")
    values = group.get(mode)
    if not isinstance(values, Mapping):
        raise StyleError(f"tokens carry no colour group for {mode!r}")
    missing = ["/".join(names) for names in SERIES_KEYS if not any(n in values for n in names)]
    if missing:
        raise StyleError(f"tokens are missing {', '.join(missing)} for {mode!r}")
    return values


def _pick(values: Mapping[str, str], names: tuple[str, ...]) -> str:
    """The first of ``names`` the tokens actually carry."""
    for name in names:
        if name in values:
            return values[name]
    raise StyleError(f"tokens are missing {'/'.join(names)}")


def chart_palette(tokens: Mapping[str, Any], mode: str) -> tuple[str, ...]:
    """The series colours for one mode, taken from the tokens in a fixed order."""
    values = _mode(tokens, mode)
    return tuple(_pick(values, names) for names in SERIES_KEYS)


def register(tokens: Mapping[str, Any]) -> dict[str, str]:
    """Publish both modes as palettes; returns the palette id per mode."""
    ids: dict[str, str] = {}
    for mode, palette_id in TOKEN_PALETTE.items():
        palettes.PALETTES[palette_id] = chart_palette(tokens, mode)
        ids[mode] = palette_id
    return ids


#: Below this a value is not a whole number any more.
WHOLE_TOLERANCE = 0.005


def thousands(value: float, _position: Any = None) -> str:
    """A grouped plain number: no 1e7 offset and no scientific notation.

    الشكل من `omni.format.numbers`، فمفيش تقريب لصفر ولا نظام أرقام تاني هنا.
    """
    if math.isnan(value) or math.isinf(value):
        return ""
    return _unified(value, "number")


@dataclass(frozen=True)
class ChartStyle:
    """How one chart is painted; every value comes from the tokens."""

    background: str | None = None
    foreground: str = "#1A1A1A"
    colours: tuple[str, ...] = ()
    show_title: bool = False
    show_caption: bool = False
    # A card already names the source beside the picture; a page handed to a
    # client has nothing else, so it keeps the line.
    show_source: bool = True
    grouped_numbers: bool = True
    font_family: str | None = None


def for_mode(tokens: Mapping[str, Any], mode: str) -> ChartStyle:
    """The style for one mode: the card surface behind a light chart, none behind a dark one."""
    values = _mode(tokens, mode)
    background = None if mode == "dark" else values.get("bg_surface")
    return ChartStyle(
        background=background,
        foreground=values["text_secondary"],
        colours=chart_palette(tokens, mode),
    )
