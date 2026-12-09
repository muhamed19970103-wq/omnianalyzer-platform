"""Colour palettes that stay readable for colour-blind readers and on screen.

Two jobs: give the renderer a categorical palette that does not rely on telling
red from green, and give the accessibility checks a real contrast number instead
of a claim. Every palette here is published as colour-blind safe; the contrast
functions compute what the reader actually sees against a stated background.
"""

from __future__ import annotations

from typing import Final

__all__ = [
    "PALETTES",
    "SEQUENTIAL",
    "PaletteError",
    "categorical",
    "check_contrast",
    "contrast_ratio",
    "relative_luminance",
    "sequential",
]

#: Categorical palettes, each published as safe for the common colour-vision
#: deficiencies. Okabe-Ito is the default because it is the one most often
#: audited in print.
PALETTES: Final[dict[str, tuple[str, ...]]] = {
    "okabe_ito": (
        "#0072B2",
        "#E69F00",
        "#009E73",
        "#D55E00",
        "#CC79A7",
        "#56B4E9",
        "#F0E442",
        "#000000",
    ),
    "ibm_cb": ("#648FFF", "#785EF0", "#DC267F", "#FE6100", "#FFB000"),
    "tol_bright": ("#4477AA", "#EE6677", "#228833", "#CCBB44", "#66CCEE", "#AA3377"),
    "tol_muted": ("#332288", "#88CCEE", "#44AA99", "#117733", "#999933", "#DDCC77"),
}

#: Sequential ramps, dark to light, for magnitudes rather than categories.
SEQUENTIAL: Final[dict[str, tuple[str, ...]]] = {
    "blue": ("#08306B", "#2171B5", "#6BAED6", "#C6DBEF", "#F7FBFF"),
    "teal": ("#00441B", "#238B45", "#66C2A4", "#B7E4C7", "#F7FCF5"),
    "grey": ("#1A1A1A", "#525252", "#969696", "#D9D9D9", "#FFFFFF"),
}

#: WCAG AA for graphical objects: 3:1 against the background is the floor.
MIN_CONTRAST: Final[float] = 3.0

#: A hex colour is a hash and six digits.
HEX_DIGITS: Final[int] = 6

#: The sRGB transfer-function knee from the WCAG definition of luminance.
SRGB_KNEE: Final[float] = 0.03928


class PaletteError(ValueError):
    """Raised when a palette identifier or a colour value is unusable."""


def _rgb(colour: str) -> tuple[float, float, float]:
    """Parse ``#rrggbb`` into 0..1 channels."""
    text = colour.strip().lstrip("#")
    if len(text) != HEX_DIGITS:
        raise PaletteError(f"{colour!r} is not a #rrggbb colour")
    try:
        return tuple(int(text[i : i + 2], 16) / 255.0 for i in (0, 2, 4))  # type: ignore[return-value]
    except ValueError as error:
        raise PaletteError(f"{colour!r} is not a #rrggbb colour") from error


def relative_luminance(colour: str) -> float:
    """WCAG relative luminance of a colour."""
    channels = []
    for value in _rgb(colour):
        channels.append(value / 12.92 if value <= SRGB_KNEE else ((value + 0.055) / 1.055) ** 2.4)
    red, green, blue = channels
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def contrast_ratio(first: str, second: str) -> float:
    """WCAG contrast ratio between two colours, from 1:1 to 21:1."""
    a = relative_luminance(first)
    b = relative_luminance(second)
    lighter, darker = max(a, b), min(a, b)
    return (lighter + 0.05) / (darker + 0.05)


def categorical(palette_id: str, count: int) -> tuple[str, ...]:
    """Return ``count`` distinct colours, cycling the palette when short."""
    palette = PALETTES.get(palette_id)
    if palette is None:
        raise PaletteError(f"unknown palette {palette_id!r}; known: {', '.join(sorted(PALETTES))}")
    if count < 1:
        raise PaletteError("count must be at least 1")
    return tuple(palette[index % len(palette)] for index in range(count))


def sequential(palette_id: str, position: float) -> str:
    """A colour along a sequential ramp, ``position`` in 0..1."""
    ramp = SEQUENTIAL.get(palette_id)
    if ramp is None:
        raise PaletteError(
            f"unknown sequential ramp {palette_id!r}; known: {', '.join(sorted(SEQUENTIAL))}"
        )
    if not 0.0 <= position <= 1.0:
        raise PaletteError("position must be between 0 and 1")
    if position == 1.0:
        return ramp[-1]
    span = len(ramp) - 1
    scaled = position * span
    index = int(scaled)
    fraction = scaled - index
    start = _rgb(ramp[index])
    end = _rgb(ramp[index + 1])
    mixed = tuple(round((a + (b - a) * fraction) * 255) for a, b in zip(start, end, strict=True))
    return "#{:02X}{:02X}{:02X}".format(*mixed)


def check_contrast(palette_id: str, *, background: str = "#FFFFFF") -> list[str]:
    """Colours in the palette that fall below the graphical contrast floor.

    An empty list is the pass. The caller decides whether a low-contrast accent
    is acceptable, but the number is measured, not assumed.
    """
    failing = []
    for colour in PALETTES.get(palette_id, ()):
        ratio = contrast_ratio(colour, background)
        if ratio < MIN_CONTRAST:
            failing.append(f"{colour} ({ratio:.2f}:1)")
    if palette_id not in PALETTES:
        raise PaletteError(f"unknown palette {palette_id!r}")
    return failing
