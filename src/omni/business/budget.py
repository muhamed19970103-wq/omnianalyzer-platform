"""Budget versus actual, with the sign convention and the direction declared.

A variance is always ``actual - budget``, so the sign keeps its plain meaning.
Whether that is good or bad depends on the line's direction: more revenue than
budget is favourable, more cost than budget is adverse. The report states both
and never calls a line favourable by the sign of the number alone. A flexible
budget scales a variable line by the volume that actually happened, so the
comparison is against the cost the volume justifies.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

__all__ = [
    "DIRECTIONS",
    "BudgetReport",
    "Variance",
    "flex",
    "report",
    "variance",
]

#: What a higher actual means for the line.
DIRECTIONS: tuple[str, ...] = ("revenue", "cost")


class BudgetError(ValueError):
    """A variance could not be computed from the inputs given."""


def _read(name: str, value: object) -> Decimal:
    """Read one amount as an exact Decimal, refusing a float."""
    if isinstance(value, Decimal):
        return value
    if isinstance(value, float):
        raise BudgetError(f"{name} is a float; pass a str or Decimal")
    try:
        return Decimal(str(value))
    except Exception as exc:
        raise BudgetError(f"{name}={value!r} is not a number") from exc


def _direction(value: str) -> str:
    """Check the direction word."""
    if value not in DIRECTIONS:
        raise BudgetError(f"direction must be one of {DIRECTIONS}, not {value!r}")
    return value


@dataclass(frozen=True)
class Variance:
    """One line compared against the budget it was given."""

    line: str
    direction: str
    budget: Decimal
    actual: Decimal
    variance: Decimal
    variance_pct: Decimal | None
    favourable: bool

    def to_dict(self) -> dict[str, Any]:
        """Canonical, JSON-safe form."""
        return {
            "line": self.line,
            "direction": self.direction,
            "budget": str(self.budget),
            "actual": str(self.actual),
            "variance": str(self.variance),
            "variance_pct": None if self.variance_pct is None else str(self.variance_pct),
            "favourable": self.favourable,
        }


def variance(
    line: str,
    budget: object,
    actual: object,
    *,
    direction: str = "cost",
    places: int = 2,
) -> Variance:
    """Compare one line with its budget.

    The variance is ``actual - budget``; the percentage is that difference over
    the budget, and it is None when the budget is zero because a percentage of
    zero has no meaning.
    """
    kind = _direction(direction)
    planned = _read("budget", budget)
    happened = _read("actual", actual)
    difference = happened - planned
    quantum = Decimal(1).scaleb(-places)
    pct: Decimal | None = None
    if planned != Decimal("0"):
        pct = (difference / planned * Decimal("100")).quantize(quantum, rounding=ROUND_HALF_UP)
    favourable = difference >= Decimal("0") if kind == "revenue" else difference <= Decimal("0")
    return Variance(
        line=line,
        direction=kind,
        budget=planned,
        actual=happened,
        variance=difference.quantize(quantum, rounding=ROUND_HALF_UP),
        variance_pct=pct,
        favourable=favourable,
    )


def flex(
    line: str,
    budget: object,
    actual: object,
    *,
    direction: str = "cost",
    budget_volume: object,
    actual_volume: object,
    variable: bool = True,
    places: int = 2,
) -> Variance:
    """Compare against a budget flexed to the volume that actually happened.

    A variable line scales with volume, so its flexed budget is the planned
    cost times the volume ratio; a fixed line keeps its planned cost. A zero
    budget volume is refused because the ratio has no meaning.
    """
    planned = _read("budget", budget)
    planned_volume = _read("budget_volume", budget_volume)
    happened_volume = _read("actual_volume", actual_volume)
    if planned_volume == Decimal("0"):
        raise BudgetError(f"{line}: budget_volume is zero, so the volume ratio is undefined")
    flexed = planned * happened_volume / planned_volume if variable else planned
    result = variance(line, flexed, actual, direction=direction, places=places)
    return Variance(
        line=result.line,
        direction=result.direction,
        budget=result.budget,
        actual=result.actual,
        variance=result.variance,
        variance_pct=result.variance_pct,
        favourable=result.favourable,
    )


@dataclass(frozen=True)
class BudgetReport:
    """Every line with its total and the worst adverse line."""

    lines: tuple[Variance, ...]
    budget_total: Decimal
    actual_total: Decimal
    variance_total: Decimal
    adverse_count: int
    worst_line: str

    def to_dict(self) -> dict[str, Any]:
        """Canonical, JSON-safe form."""
        return {
            "lines": [line.to_dict() for line in self.lines],
            "budget_total": str(self.budget_total),
            "actual_total": str(self.actual_total),
            "variance_total": str(self.variance_total),
            "adverse_count": self.adverse_count,
            "worst_line": self.worst_line,
        }


def report(rows: Iterable[Mapping[str, Any]], *, places: int = 2) -> BudgetReport:
    """Build the report from rows of ``line``, ``budget``, ``actual``, ``direction``.

    Totals add lines that share a direction, because adding revenue to cost
    would produce a number that means nothing. A mixed report is refused with
    the two directions named.
    """
    lines: list[Variance] = []
    for row in rows:
        try:
            name = str(row["line"])
            kind = str(row.get("direction", "cost"))
        except KeyError as exc:
            raise BudgetError(f"row is missing {exc.args[0]!r}") from exc
        lines.append(variance(name, row["budget"], row["actual"], direction=kind, places=places))
    if not lines:
        raise BudgetError("a report needs at least one line")
    directions = {line.direction for line in lines}
    if len(directions) > 1:
        raise BudgetError(
            f"totals cannot mix directions {sorted(directions)}; report each separately"
        )
    quantum = Decimal(1).scaleb(-places)
    budget_total = sum((line.budget for line in lines), Decimal("0"))
    actual_total = sum((line.actual for line in lines), Decimal("0"))
    adverse = [line for line in lines if not line.favourable]
    worst = max(adverse, key=lambda line: abs(line.variance), default=None)
    return BudgetReport(
        lines=tuple(lines),
        budget_total=budget_total.quantize(quantum, rounding=ROUND_HALF_UP),
        actual_total=actual_total.quantize(quantum, rounding=ROUND_HALF_UP),
        variance_total=(actual_total - budget_total).quantize(quantum, rounding=ROUND_HALF_UP),
        adverse_count=len(adverse),
        worst_line="" if worst is None else worst.line,
    )
