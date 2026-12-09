"""The merged design's numbers, read from the one token file the design ships.

``assets/theme/tokens.final.json`` is the file the approved mockup was built
from, so every measure, colour, radius and type size the component library uses
is read here rather than typed into a widget. ``tokens.json`` beside it is the
same data with a few colours resolved for the shell's stylesheet; the components
read the design's own file so the two cannot drift apart.
"""

from __future__ import annotations

import json
import re
from functools import cache
from pathlib import Path
from typing import Any

__all__ = [
    "DESIGN_FILE",
    "MODES",
    "DesignError",
    "check_mode",
    "colour",
    "content_pad",
    "font_size",
    "line_height",
    "metric",
    "radius",
    "rgb",
    "space",
    "state_fill",
    "state_fill_parts",
    "state_ink",
    "tint",
    "tint_parts",
    "tokens",
    "weight",
]

THEME_DIR = Path(__file__).resolve().parents[1] / "assets" / "theme"
DESIGN_FILE = THEME_DIR / "tokens.final.json"

#: The two modes the design draws, and the only ones a component accepts.
MODES: tuple[str, ...] = ("light", "dark")

#: A padding token carries two lengths: vertical first, then horizontal.
_PAD_VALUES = 2

_ALPHA = re.compile(r"@(\d+)%")
_HEX = re.compile(r"^#([0-9A-Fa-f]{6})$")


class DesignError(KeyError):
    """A name the design's token file does not carry."""


@cache
def tokens() -> dict[str, Any]:
    """The design's token file, parsed once."""
    payload: dict[str, Any] = json.loads(DESIGN_FILE.read_text(encoding="utf-8"))
    return payload


def check_mode(mode: str) -> str:
    """Refuse a mode the design does not draw."""
    if mode not in MODES:
        raise ValueError(f"unknown mode {mode!r}; expected one of {', '.join(MODES)}")
    return mode


def _group(name: str) -> dict[str, Any]:
    group = tokens().get(name)
    if not isinstance(group, dict):
        raise DesignError(f"the design has no {name!r} group")
    return group


def _value(group: str, name: str) -> Any:
    block = _group(group)
    if name not in block:
        raise DesignError(f"the design has no {group}.{name}")
    return block[name]


def metric(name: str) -> int:
    """One pixel measure of the design, as a whole number of pixels."""
    return int(_value("metrics", name))


def content_pad() -> tuple[int, int]:
    """The design's page padding as (vertical, horizontal) pixels."""
    raw = str(_value("metrics", "content_pad"))
    parts = [int(piece.removesuffix("px")) for piece in raw.split() if piece.endswith("px")]
    if len(parts) != _PAD_VALUES:
        raise DesignError(f"content_pad is not a two-value length: {raw!r}")
    return parts[0], parts[1]


def space(step: str) -> int:
    """One step of the design's spacing scale."""
    return int(_value("space", step))


def radius(name: str) -> int:
    """One of the design's corner radii."""
    return int(_value("radius", name))


def font_size(name: str) -> float:
    """One of the design's type sizes, in pixels."""
    sizes = _group("typography")["size_px"]
    if name not in sizes:
        raise DesignError(f"the design has no type size {name!r}")
    return float(sizes[name])


def weight(name: str) -> int:
    """One of the design's font weights."""
    return int(_group("typography")["weight"][name])


def line_height(name: str = "normal") -> float:
    """One of the design's line heights, as a multiple of the type size."""
    return float(_group("typography")["line_height"][name])


def colour(role: str, mode: str = "light") -> str:
    """One colour of one mode, as the design writes it."""
    modes = _group("color")
    if mode not in modes:
        raise DesignError(f"the design has no colours for {mode!r}")
    palette = modes[mode]
    if role not in palette:
        raise DesignError(f"the design has no colour {role!r} in {mode}")
    return str(palette[role])


def rgb(role: str, mode: str = "light") -> tuple[int, int, int]:
    """One colour as three channels, for a painter that cannot read a stylesheet."""
    match = _HEX.match(colour(role, mode))
    if match is None:
        raise DesignError(f"{role!r} is not a plain colour")
    value = match.group(1)
    return tuple(int(value[index : index + 2], 16) for index in (0, 2, 4))  # type: ignore[return-value]


def tint_parts(role: str, alpha: float, mode: str = "light") -> tuple[int, int, int, int]:
    """A colour at a fraction of its strength, as four channels.

    Qt's stylesheets take an alpha channel on the 0-255 scale, and a fraction
    written there is read as zero; so the alpha is rounded to a byte here and
    every wash in the library goes through this one function.
    """
    red, green, blue = rgb(role, mode)
    return red, green, blue, max(0, min(255, round(alpha * 255)))


def tint(role: str, alpha: float, mode: str = "light") -> str:
    """The same colour at a fraction of its strength, as a stylesheet writes it."""
    red, green, blue, byte = tint_parts(role, alpha, mode)
    return f"rgba({red},{green},{blue},{byte})"


def _state(group: str, key: str) -> str:
    states = _group("states")
    if group not in states or key not in states[group]:
        raise DesignError(f"the design has no state {group}.{key}")
    return str(states[group][key])


def _state_parts(group: str, key: str) -> tuple[str, str]:
    """A design state's two halves: what fills it and what writes in it."""
    parts = [part.strip() for part in _state(group, key).split(",") if part.strip()]
    ink = next((part for part in parts if part.split()[-1] == "text"), "")
    fill = next((part for part in parts if part != ink), "")
    if not fill or not ink:
        raise DesignError(f"the state {group}.{key} does not name a fill and an ink")
    return fill, ink


def state_fill_parts(group: str, key: str, mode: str = "light") -> tuple[int, int, int, int]:
    """The background of a design state as four channels, for a painter."""
    token = _state_parts(group, key)[0].split()[0]
    match = _ALPHA.search(token)
    if match is None:
        red, green, blue = rgb(token, mode)
        return red, green, blue, 255
    return tint_parts(token.split("@", 1)[0], int(match.group(1)) / 100, mode)


def state_fill(group: str, key: str, mode: str = "light") -> str:
    """The background a design state paints, from the state's own wording.

    The token file writes a state as ``success@10% bg, success text`` or as
    ``bg_selected, accent_primary text``: the first is a colour at a strength,
    the second a colour of its own.
    """
    token = _state_parts(group, key)[0].split()[0]
    match = _ALPHA.search(token)
    if match is None:
        return colour(token, mode)
    return tint(token.split("@", 1)[0], int(match.group(1)) / 100, mode)


def state_ink(group: str, key: str, mode: str = "light") -> str:
    """The colour of the words a design state writes them in."""
    return colour(_state_parts(group, key)[1].split()[0], mode)
