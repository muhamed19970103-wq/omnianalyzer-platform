"""White-label identity: the name, the mark and the accent a build carries.

One configuration file names the product, its logo and its accent colour, and
this module refuses an accent that cannot be read on its own surface. The rules
are WCAG 2.2 AA (4.5:1 for body text, 3:1 for large text and interface parts),
computed here in plain arithmetic so the check runs without Qt and without a
screen.

Nothing here draws. The interface reads the validated configuration and paints
it, so a build's identity is data rather than code.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

__all__ = [
    "ACCENT_MIN_CONTRAST",
    "BrandConfig",
    "BrandError",
    "contrast_ratio",
    "load_brand",
    "readable_on",
    "relative_luminance",
    "validate_brand",
]

#: WCAG 2.2 AA asks 4.5:1 for text; an accent is used for text and for parts.
ACCENT_MIN_CONTRAST = 4.5

#: A ``#RRGGBB`` colour carries six hex digits.
HEX_LENGTH = 6

#: The sRGB channel below which the linear part of the WCAG formula applies.
LINEAR_THRESHOLD = 0.03928

#: The surfaces an accent has to survive on.
SURFACES: dict[str, str] = {"light": "#FFFFFF", "dark": "#111418"}


class BrandError(ValueError):
    """Raised when a brand configuration would be unreadable or ambiguous."""


def _channels(colour: str) -> tuple[float, float, float]:
    """The three channels of a ``#RRGGBB`` colour, as 0..1 floats."""
    text = colour.strip().lstrip("#")
    if len(text) != HEX_LENGTH:
        raise BrandError(f"لون غير صالح: {colour!r} — المطلوب #RRGGBB")
    try:
        red, green, blue = (int(text[index : index + 2], 16) / 255 for index in (0, 2, 4))
    except ValueError as exc:
        raise BrandError(f"لون غير صالح: {colour!r} — المطلوب #RRGGBB") from exc
    return red, green, blue


def relative_luminance(colour: str) -> float:
    """The WCAG relative luminance of a colour."""

    def linear(channel: float) -> float:
        if channel <= LINEAR_THRESHOLD:
            return channel / 12.92
        return float(((channel + 0.055) / 1.055) ** 2.4)

    red, green, blue = _channels(colour)
    return 0.2126 * linear(red) + 0.7152 * linear(green) + 0.0722 * linear(blue)


def contrast_ratio(first: str, second: str) -> float:
    """The WCAG contrast ratio between two colours, from 1.0 to 21.0."""
    one, two = relative_luminance(first), relative_luminance(second)
    lighter, darker = max(one, two), min(one, two)
    return round((lighter + 0.05) / (darker + 0.05), 2)


@dataclass(frozen=True)
class BrandConfig:
    """One build's identity, as data."""

    name: str = "OmniAnalyzer"
    accent: str = "#1F6FEB"
    logo: Path | None = None
    locale: str = "ar"
    theme: str = "light"
    strings: dict[str, str] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        """The configuration as plain data."""
        return {
            "name": self.name,
            "accent": self.accent,
            "logo": str(self.logo) if self.logo else None,
            "locale": self.locale,
            "theme": self.theme,
            "strings": dict(self.strings),
        }


def validate_brand(config: BrandConfig) -> dict[str, float]:
    """Refuse an identity that cannot be read, and report the ratios it passed.

    The returned mapping is the contrast of the accent against each surface, so
    a caller can log what it accepted instead of only what it refused.
    """
    if not config.name.strip():
        raise BrandError("اسم المنتج مطلوب")
    if config.locale not in {"ar", "en"}:
        raise BrandError(f"لغة غير مدعومة: {config.locale!r} — المتاح ar أو en")
    if config.logo is not None and not Path(config.logo).exists():
        raise BrandError(f"الشعار غير موجود: {config.logo}")
    if config.theme not in SURFACES:
        raise BrandError(f"ثيم غير مدعوم: {config.theme!r} — المتاح {', '.join(SURFACES)}")
    ratios = {
        surface: contrast_ratio(config.accent, colour) for surface, colour in SURFACES.items()
    }
    chosen = ratios[config.theme]
    if chosen < ACCENT_MIN_CONTRAST:
        raise BrandError(
            f"اللون {config.accent} على سطح {config.theme} نسبته {chosen}:1 "
            f"وأقل من {ACCENT_MIN_CONTRAST}:1 المطلوبة لقراءة النص"
        )
    return ratios


def readable_on(colour: str) -> str:
    """Black or white, whichever is easier to read on this colour.

    A white-label accent is the customer's choice, so the text drawn on top of
    it cannot be a constant: it is picked here by the same contrast arithmetic
    the rest of the module uses.
    """
    on_black = contrast_ratio(colour, "#000000")
    on_white = contrast_ratio(colour, "#FFFFFF")
    return "#000000" if on_black >= on_white else "#FFFFFF"


#: The keys a brand file may carry; anything else is a typo, not a feature.
BRAND_KEYS: frozenset[str] = frozenset({"name", "accent", "logo", "locale", "theme", "strings"})


def load_brand(path: str | Path) -> BrandConfig:
    """Read one build's identity from a JSON file and validate it.

    A logo path is resolved against the file that names it, so a brand folder
    can travel with its own mark. Every rule in :func:`validate_brand` applies,
    which means an unreadable accent is refused at load time rather than painted.
    """
    source = Path(path)
    raw = json.loads(source.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise BrandError(f"ملف هوية غير صالح: {source} — المطلوب كائن JSON")
    unknown = set(raw) - BRAND_KEYS
    if unknown:
        raise BrandError(f"مفتاح غير معروف في ملف الهوية: {', '.join(sorted(unknown))}")
    logo = raw.get("logo")
    logo_path = None
    if logo:
        candidate = Path(str(logo))
        logo_path = candidate if candidate.is_absolute() else source.parent / candidate
    strings = raw.get("strings") or {}
    if not isinstance(strings, dict):
        raise BrandError("حقل النصوص في ملف الهوية يجب أن يكون كائنًا")
    config = BrandConfig(
        name=str(raw.get("name", BrandConfig.name)),
        accent=str(raw.get("accent", BrandConfig.accent)),
        logo=logo_path,
        locale=str(raw.get("locale", BrandConfig.locale)),
        theme=str(raw.get("theme", BrandConfig.theme)),
        strings={str(key): str(value) for key, value in strings.items()},
    )
    validate_brand(config)
    return config
