"""Scenario analysis: several named cases against one base, and one-line sensitivity.

A case is a set of factors applied to named lines of a base (the same rule as
:func:`omni.business.cashflow.scenario`). This module compares cases with the
base line by line and says how far each total moved, so a reader sees the
assumption and its effect side by side. Percent change is ``None`` when the base
total is zero, never a made-up number.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from omni.business.cashflow import CashFlowError, Scenario, scenario

__all__ = ["CaseResult", "Comparison", "SensitivityPoint", "compare_cases", "sensitivity"]


@dataclass(frozen=True)
class CaseResult:
    """One case against the base."""

    scenario: Scenario
    delta_total: Decimal
    delta_pct: Decimal | None
    line_deltas: dict[str, Decimal]

    def to_dict(self) -> dict[str, Any]:
        """Canonical, JSON-safe form."""
        return {
            **self.scenario.to_dict(),
            "delta_total": str(self.delta_total),
            "delta_pct": None if self.delta_pct is None else str(self.delta_pct),
            "line_deltas": {k: str(v) for k, v in self.line_deltas.items()},
        }


@dataclass(frozen=True)
class Comparison:
    """The base and every case, in the order the cases were given."""

    base: Scenario
    cases: tuple[CaseResult, ...]

    def to_dict(self) -> dict[str, Any]:
        """Canonical, JSON-safe form."""
        return {"base": self.base.to_dict(), "cases": [c.to_dict() for c in self.cases]}


@dataclass(frozen=True)
class SensitivityPoint:
    """The total when one line is scaled by one factor."""

    factor: Decimal
    total: Decimal
    delta_total: Decimal


def _pct(delta: Decimal, base: Decimal, places: int) -> Decimal | None:
    if base == 0:
        return None
    return (delta / abs(base) * 100).quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)


def compare_cases(
    base: Mapping[str, object],
    cases: Mapping[str, Mapping[str, object]],
    *,
    places: int = 2,
) -> Comparison:
    """Run each named case and report its distance from the unscaled base."""
    if not cases:
        raise CashFlowError("compare_cases needs at least one case")
    reference = scenario("base", base, {}, places=places)
    out: list[CaseResult] = []
    for name, factors in cases.items():
        case = scenario(name, base, factors, places=places)
        deltas = {k: case.lines[k] - reference.lines[k] for k in case.lines}
        delta_total = case.total - reference.total
        out.append(
            CaseResult(case, delta_total, _pct(delta_total, reference.total, places), deltas)
        )
    return Comparison(reference, tuple(out))


def sensitivity(
    base: Mapping[str, object],
    line: str,
    factors: Sequence[object],
    *,
    places: int = 2,
) -> tuple[SensitivityPoint, ...]:
    """Total of the base when only ``line`` is scaled, for each factor given."""
    if not factors:
        raise CashFlowError("sensitivity needs at least one factor")
    reference = scenario("base", base, {}, places=places)
    points: list[SensitivityPoint] = []
    for factor in factors:
        case = scenario(f"{line}x{factor}", base, {line: factor}, places=places)
        points.append(
            SensitivityPoint(Decimal(str(factor)), case.total, case.total - reference.total)
        )
    return tuple(points)
