"""Tolerance checks with both limits declared.

A check passes when the difference is inside the absolute tolerance or inside
the relative tolerance, and the report says which one carried it, the margin
left, and the exact difference. A negative tolerance is refused, because a
negative allowance cannot mean anything.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from omni.engineering.units import UnitError, UnitTable

__all__ = ["ToleranceResult", "check", "check_many"]


@dataclass(frozen=True)
class ToleranceResult:
    """One tolerance decision with its arithmetic shown."""

    measured: Decimal
    nominal: Decimal
    unit: str
    difference: Decimal
    absolute_tolerance: Decimal
    relative_tolerance: Decimal
    passed_by: str
    margin: Decimal

    @property
    def passed(self) -> bool:
        """True when at least one declared tolerance carried the check."""
        return self.passed_by != ""

    def to_dict(self) -> dict[str, Any]:
        """Canonical, JSON-safe form."""
        return {
            "measured": str(self.measured),
            "nominal": str(self.nominal),
            "unit": self.unit,
            "difference": str(self.difference),
            "absolute_tolerance": str(self.absolute_tolerance),
            "relative_tolerance": str(self.relative_tolerance),
            "passed": self.passed,
            "passed_by": self.passed_by,
            "margin": str(self.margin),
        }


def check(
    measured: str | Decimal,
    nominal: str | Decimal,
    *,
    unit: str = "",
    absolute_tolerance: str | Decimal = "0",
    relative_tolerance: str | Decimal = "0",
) -> ToleranceResult:
    """Compare a measured value with a nominal one under declared tolerances.

    ``margin`` is the headroom left under whichever tolerance passed, and the
    negative of the overshoot when nothing passed, so a failing check still
    reports a number rather than only a verdict.
    """

    def _dec(value: object, name: str) -> Decimal:
        if isinstance(value, Decimal):
            return value
        if isinstance(value, float):
            raise UnitError(f"{name} is a float; pass a str or Decimal")
        return Decimal(str(value))

    measured_value = _dec(measured, "measured")
    nominal_value = _dec(nominal, "nominal")
    absolute = _dec(absolute_tolerance, "absolute_tolerance")
    relative = _dec(relative_tolerance, "relative_tolerance")
    if absolute < Decimal("0") or relative < Decimal("0"):
        raise UnitError("a tolerance cannot be negative")

    difference = measured_value - nominal_value
    abs_limit = absolute
    rel_limit = abs(nominal_value) * relative
    inside_abs = abs(difference) <= abs_limit
    inside_rel = rel_limit > Decimal("0") and abs(difference) <= rel_limit

    if inside_abs and inside_rel:
        passed_by = "absolute+relative"
        margin = min(abs_limit, rel_limit) - abs(difference)
    elif inside_abs:
        passed_by = "absolute"
        margin = abs_limit - abs(difference)
    elif inside_rel:
        passed_by = "relative"
        margin = rel_limit - abs(difference)
    else:
        passed_by = ""
        margin = -abs(difference) + max(abs_limit, rel_limit)

    return ToleranceResult(
        measured=measured_value,
        nominal=nominal_value,
        unit=unit,
        difference=difference,
        absolute_tolerance=absolute,
        relative_tolerance=relative,
        passed_by=passed_by,
        margin=margin,
    )


def check_many(
    rows: list[Mapping[str, Any]],
    *,
    unit: str = "",
    absolute_tolerance: str | Decimal = "0",
    relative_tolerance: str | Decimal = "0",
    table: UnitTable | None = None,
) -> dict[str, Any]:
    """Run the check over rows that may state their own unit, converting first.

    With a ``table``, a row's measured and nominal values are converted to
    ``unit`` before the check, and a row whose units cannot be converted is
    reported as an error rather than skipped.
    """
    results = []
    failures = 0
    for index, row in enumerate(rows):
        row_unit = str(row.get("unit") or unit)
        measured = row["measured"]
        nominal = row["nominal"]
        if table is not None and row_unit and unit and row_unit != unit:
            measured = table.convert(measured, row_unit, unit)
            nominal = table.convert(nominal, row_unit, unit)
        result = check(
            measured,
            nominal,
            unit=unit or row_unit,
            absolute_tolerance=row.get("absolute_tolerance", absolute_tolerance),
            relative_tolerance=row.get("relative_tolerance", relative_tolerance),
        )
        if not result.passed:
            failures += 1
        results.append({"row": index, **result.to_dict()})
    return {"results": results, "count": len(results), "failures": failures}
