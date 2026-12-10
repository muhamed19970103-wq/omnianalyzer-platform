"""The report's shape, read from the design's one token file.

``tokens.final.json`` is the file the approved mockup was built from and the file
the interface reads, so a report uses the same type sizes, spacing and colours as
the screen it came from. Nothing here carries a length written by hand: every
number in a report's stylesheet is a named token.

The file is data, not the interface package. This module reads it by path and
imports nothing from ``omni.ui``, because a report is rendered headless (CLI,
service, batch) where no window exists.
"""

from __future__ import annotations

import json
from functools import cache
from pathlib import Path
from typing import Any

__all__ = [
    "POINTS_PER_PIXEL",
    "PRINT_FACTOR",
    "THEME_FILE",
    "DesignError",
    "colour",
    "family",
    "line_height",
    "points",
    "size_px",
    "space",
]

#: The design's token file, beside the interface package that reads it too.
THEME_FILE = Path(__file__).resolve().parents[1] / "ui" / "assets" / "theme" / "tokens.final.json"

#: A CSS pixel in typographic points: 96 px to the inch, 72 points to the inch,
#: so one pixel is 0.75 of a point. The Word and PDF exports use it so a page
#: prints at the size the HTML shows. It was written upside down (96/72), which
#: set the Word body at 15.3 pt instead of the design's 8.6 pt.
POINTS_PER_PIXEL = 72 / 96

#: The screen's sizes are drawn for a dense desktop window; a page that is
#: printed and read on paper wants them a little larger. 1.16 x the pixel-to-point
#: conversion gives a 10 pt body, an 18 pt title and an 8.7 pt footnote out of the
#: design's own tokens, so the token file stays the one source of shape and the
#: report stays readable on A4. The HTML report does not use this factor: a
#: browser already lays the page out for the screen it is on.
PRINT_FACTOR = 1.16


class DesignError(KeyError):
    """A name the design's token file does not carry."""


@cache
def tokens() -> dict[str, Any]:
    """The design's token file, parsed once."""
    try:
        payload: dict[str, Any] = json.loads(THEME_FILE.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:  # pragma: no cover - the file ships with the package
        raise DesignError(f"the design's token file is missing: {THEME_FILE}") from exc
    return payload


def _named(table: str, name: str) -> Any:
    """One entry of one token table, refused by name when it is not there."""
    section = tokens().get(table)
    if not isinstance(section, dict) or name not in section:
        raise DesignError(f"no {table}.{name} in {THEME_FILE.name}")
    return section[name]


def family() -> str:
    """The type stack a report is set in: the design's face, then its fallbacks."""
    typography = tokens()["typography"]["family"]
    stack = [str(typography["primary"]), *(str(item) for item in typography["fallback"])]
    return ", ".join(f'"{item}"' for item in stack) + ", sans-serif"


def size_px(name: str) -> float:
    """A type size from the design, in CSS pixels."""
    return float(_named("typography", "size_px")[name])


def points(name: str) -> float:
    """The same type size in points, for a document that is printed."""
    return size_px(name) * POINTS_PER_PIXEL * PRINT_FACTOR


def weight(name: str) -> int:
    """A font weight from the design."""
    return int(_named("typography", "weight")[name])


def line_height(name: str) -> float:
    """A line height multiplier from the design."""
    return float(_named("typography", "line_height")[name])


def space(name: str) -> float:
    """A spacing step from the design, in CSS pixels."""
    return float(_named("space", name))


def colour(name: str, mode: str = "light") -> str:
    """A colour from the design's variables, given as ``--text`` or ``text``."""
    variables = tokens()["color_vars"][mode]
    key = name if name.startswith("--") else f"--{name}"
    if key not in variables:
        raise DesignError(f"no colour {key} in {THEME_FILE.name}")
    return str(variables[key])
