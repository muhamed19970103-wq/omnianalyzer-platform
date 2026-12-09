"""Mirroring: what turns around when the interface reads right to left.

An arrow that means "forward" points right in English and left in Arabic, and a
categorical chart reads its first category on the right. Both are decisions
about direction, so they live here as plain data and plain functions, and the
drawing code asks this module instead of deciding on its own.

Nothing here draws or imports Qt: :mod:`omni.ui.brand` turns these answers into
flipped pixmaps and axis placement.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from typing import Any

__all__ = [
    "AXIS_ALIGNMENT",
    "MIRRORED_ICONS",
    "RTL_LOCALES",
    "axis_alignment",
    "category_order",
    "direction",
    "is_rtl",
    "mirror_icon_name",
    "orient",
]

#: The languages that read right to left.
RTL_LOCALES: frozenset[str] = frozenset({"ar", "he", "fa", "ur"})

#: Icon names whose meaning is a direction, so they flip in a right-to-left build.
MIRRORED_ICONS: frozenset[str] = frozenset(
    {
        "align_left",
        "align_right",
        "arrow_left",
        "arrow_right",
        "back",
        "bullet_list",
        "chevron_left",
        "chevron_right",
        "first",
        "forward",
        "indent",
        "last",
        "next",
        "outdent",
        "previous",
        "quote",
        "redo",
        "reply",
        "send",
        "undo",
    }
)

#: Where the categorical axis starts, per direction.
AXIS_ALIGNMENT: dict[str, str] = {"rtl": "right", "ltr": "left"}


def is_rtl(locale: str) -> bool:
    """Whether a language reads right to left, region subtag or not."""
    return locale.split("-", maxsplit=1)[0].split("_", maxsplit=1)[0].lower() in RTL_LOCALES


def direction(locale: str) -> str:
    """``rtl`` or ``ltr``, for a layout direction or a chart axis."""
    return "rtl" if is_rtl(locale) else "ltr"


def mirror_icon_name(name: str, locale: str) -> str:
    """The name of the icon a right-to-left build should draw instead.

    A name outside :data:`MIRRORED_ICONS` is a shape with no direction in it (a
    disk, a magnifier), so it is returned unchanged.
    """
    if is_rtl(locale) and name in MIRRORED_ICONS:
        return f"{name}_mirrored"
    return name


def category_order(values: Sequence[Any], locale: str) -> list[Any]:
    """The categories of a chart, in the order the reader expects them.

    In Arabic the first category sits on the right, which is the last slot of a
    left-to-right axis, so the list is reversed rather than the axis moved: the
    chart keeps its own drawing code untouched.
    """
    return list(reversed(list(values))) if is_rtl(locale) else list(values)


def orient(pairs: Iterable[tuple[Any, Any]], locale: str) -> list[tuple[Any, Any]]:
    """Category/value pairs in reading order, values travelling with their label."""
    return category_order(list(pairs), locale)


def axis_alignment(locale: str) -> str:
    """Where a categorical axis begins: ``right`` in Arabic, ``left`` in English."""
    return AXIS_ALIGNMENT[direction(locale)]
