"""One catalog of user-facing strings, in Arabic and in English.

Every string the interface shows comes from here, so a build can be translated
without touching the screens: the code asks for a key, and the catalog answers
in the active language. A key that is missing is an error rather than a silent
empty label, and the two catalogs are kept at the same size by
:func:`missing_keys`, which the test suite runs over both files.

The catalog is plain data and plain arithmetic; it imports no Qt and draws
nothing. A white-label build may override single keys through
:func:`set_overrides`, which is how a customer's own wording reaches the screen
without forking the catalog.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path

from omni.branding.rtl import direction as rtl_direction

__all__ = [
    "DEFAULT_LOCALE",
    "LOCALES",
    "STRING_DIR",
    "CatalogError",
    "available_keys",
    "current_locale",
    "direction",
    "load_catalog",
    "missing_keys",
    "set_locale",
    "set_overrides",
    "t",
    "translate",
]

#: Arabic is the language the product was built in, and the fallback.
DEFAULT_LOCALE = "ar"

#: The languages the catalog carries.
LOCALES: tuple[str, ...] = ("ar", "en")

#: Where the catalogs live, beside this module.
STRING_DIR = Path(__file__).with_name("strings")


@dataclass
class _Settings:
    """The live settings: the language in use and a build's own wording."""

    locale: str = DEFAULT_LOCALE
    overrides: dict[str, str] = field(default_factory=dict)


_SETTINGS = _Settings()


class CatalogError(KeyError):
    """Raised when a key is unknown or a template is missing a value."""


@cache
def load_catalog(locale: str) -> dict[str, str]:
    """The whole catalog for one language, as a key to text mapping."""
    if locale not in LOCALES:
        raise CatalogError(f"لغة غير مدعومة: {locale!r} — المتاح {', '.join(LOCALES)}")
    path = STRING_DIR / f"{locale}.json"
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict) or not raw:
        raise CatalogError(f"ملف نصوص فارغ أو غير صالح: {path.name}")
    for key, value in raw.items():
        if not isinstance(key, str) or not isinstance(value, str):
            raise CatalogError(f"مفتاح أو نص ليس سلسلة في {path.name}: {key!r}")
        if not key.strip():
            raise CatalogError(f"مفتاح فارغ في {path.name}")
    return raw


def available_keys(locale: str = DEFAULT_LOCALE) -> set[str]:
    """Every key one catalog carries."""
    return set(load_catalog(locale))


def missing_keys(locale: str) -> list[str]:
    """The keys the other catalogs carry and this one does not, sorted."""
    here = available_keys(locale)
    there: set[str] = set()
    for other in LOCALES:
        if other != locale:
            there |= available_keys(other)
    return sorted(there - here)


def translate(key: str, locale: str = DEFAULT_LOCALE, **params: object) -> str:
    """One string, in one language, with its placeholders filled.

    A key nobody wrote, or a template whose placeholder has no value, raises
    rather than showing a half-built label: a missing word is a defect the
    tests should catch, not a blank the user reads.
    """
    catalog = load_catalog(locale)
    overrides = _overrides()
    if key in overrides:
        text = overrides[key]
    elif key in catalog:
        text = catalog[key]
    else:
        raise CatalogError(f"مفتاح غير موجود في {locale}: {key}")
    if not params and "{" not in text:
        return text
    try:
        return text.format_map(params)
    except KeyError as exc:
        raise CatalogError(f"قيمة ناقصة للمفتاح {key}: {exc.args[0]}") from exc


def _overrides() -> dict[str, str]:
    """A build's own wording, laid over the catalog."""
    return dict(_SETTINGS.overrides)


def t(key: str, **params: object) -> str:
    """One string in the language the interface is painting in."""
    return translate(key, current_locale(), **params)


def current_locale() -> str:
    """The language in use."""
    return _SETTINGS.locale


def set_locale(locale: str) -> str:
    """Switch the language, and hand it back."""
    if locale not in LOCALES:
        raise CatalogError(f"لغة غير مدعومة: {locale!r} — المتاح {', '.join(LOCALES)}")
    _SETTINGS.locale = locale
    return locale


def set_overrides(overrides: dict[str, str] | None) -> dict[str, str]:
    """Lay a build's own wording over the catalog; an empty mapping clears it."""
    for key, value in (overrides or {}).items():
        if not key.strip() or not value.strip():
            raise CatalogError(f"تجاوز غير صالح: {key!r}")
    _SETTINGS.overrides = dict(overrides or {})
    return _overrides()


def direction(locale: str = DEFAULT_LOCALE) -> str:
    """``rtl`` or ``ltr``, the same answer :mod:`omni.branding.rtl` gives."""
    return rtl_direction(locale)
