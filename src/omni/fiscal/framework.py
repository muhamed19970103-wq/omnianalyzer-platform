"""The reporting framework a figure was prepared under: IFRS, GAAP, or neither stated.

No standard text is stored in this repository, so nothing here converts or
compares figures across frameworks. A figure carries its framework; comparing
two frameworks is refused until a documented mapping exists. Every item is
"لم يُختبر". No network is used here.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

__all__ = ["FRAMEWORKS", "FrameworkError", "FrameworkFigure", "compare", "tag"]

FRAMEWORKS: tuple[str, ...] = ("IFRS", "US_GAAP", "EGYPTIAN_ACCOUNTING_STANDARDS", "UNSPECIFIED")
STATUS_AR = "لم يُختبر"


class FrameworkError(ValueError):
    """Raised when a framework is unknown or two frameworks are mixed without a map."""


@dataclass(frozen=True)
class FrameworkFigure:
    """A figure and the framework it was prepared under."""

    label: str
    amount: Decimal
    framework: str
    status_ar: str = STATUS_AR


def tag(label: str, amount: str | Decimal, framework: str) -> FrameworkFigure:
    """Record a figure with its framework, refusing an unknown framework name."""
    if framework not in FRAMEWORKS:
        raise FrameworkError(f"unknown framework {framework!r}; known: {list(FRAMEWORKS)}")
    return FrameworkFigure(label, Decimal(str(amount)), framework)


def compare(a: FrameworkFigure, b: FrameworkFigure) -> Decimal:
    """The difference ``a - b``, only when both were prepared under the same framework."""
    if a.framework != b.framework or "UNSPECIFIED" in (a.framework, b.framework):
        raise FrameworkError(
            f"{a.framework} and {b.framework} figures are not comparable: "
            "no documented mapping between frameworks is stored"
        )
    return a.amount - b.amount
