"""Round-number and threshold analysis.

People invent numbers at round figures and stop just under an approval limit.
Both leave a trace in the digits: a large share of exact multiples of a round base,
or a pile-up of values immediately below a threshold.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any

#: The smallest base that still means "a round number".
MIN_BASE = 10


@dataclass(frozen=True, slots=True)
class RoundnessReport:
    """How many values are exact multiples of a base, and which ones."""

    base: int
    total: int
    rounded: int
    ratio: float
    repeated_tails: tuple[tuple[str, int], ...]
    examples: tuple[str, ...]

    def to_dict(self) -> dict[str, object]:
        """A JSON-ready view."""
        return {
            "base": self.base,
            "total": self.total,
            "rounded": self.rounded,
            "ratio": round(self.ratio, 6),
            "repeated_tails": [
                {"tail": tail, "count": count} for tail, count in self.repeated_tails
            ],
            "examples": list(self.examples),
        }


def _decimal(value: Any) -> Decimal | None:
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None


def roundness(values: list[Any], *, base: int = 1000, top: int = 5) -> RoundnessReport:
    """Count values that are exact multiples of ``base`` and the repeated tails."""
    if base < MIN_BASE:
        raise ValueError("base must be at least ten")
    usable = [number for number in (_decimal(value) for value in values) if number is not None]
    step = Decimal(base)
    rounded = [number for number in usable if number != 0 and number % step == 0]
    tails = Counter(format(number, "f").split(".")[0][-2:] for number in rounded)
    return RoundnessReport(
        base=base,
        total=len(usable),
        rounded=len(rounded),
        ratio=(len(rounded) / len(usable)) if usable else 0.0,
        repeated_tails=tuple(tails.most_common(top)),
        examples=tuple(format(number, "f") for number in rounded[:top]),
    )


def threshold_clustering(
    values: list[Any], *, threshold: Decimal | str, window: Decimal | str
) -> dict[str, object]:
    """Compare the count just below a threshold with the count just above it.

    A cluster just below an approval limit is the shape of split purchases. The
    window is declared by the caller, because the right width depends on the
    ledger: a 1,000-unit window makes sense for a 10,000-unit limit and not for a
    100,000-unit one.
    """
    limit = Decimal(str(threshold))
    width = Decimal(str(window))
    if width <= 0:
        raise ValueError("window must be positive")
    usable = [number for number in (_decimal(value) for value in values) if number is not None]
    below = [number for number in usable if limit - width <= number < limit]
    at_or_above = [number for number in usable if limit <= number < limit + width]
    ratio = (len(below) / len(at_or_above)) if at_or_above else float(len(below))
    return {
        "threshold": format(limit, "f"),
        "window": format(width, "f"),
        "below": len(below),
        "at_or_above": len(at_or_above),
        "ratio": round(ratio, 6),
        "examples_below": [format(number, "f") for number in sorted(below, reverse=True)[:5]],
    }
