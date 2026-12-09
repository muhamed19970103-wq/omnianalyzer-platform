"""Reliability arithmetic for repairable and non-repairable items.

Everything here is a closed-form calculation on the data given: mean time
between failures from observed intervals, exponential reliability, and the
availability ratio. No table is used, so no constant is claimed; the model
assumption (constant failure rate) is stated in every result, because the
numbers are only as good as that assumption.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

__all__ = ["Reliability", "availability", "mtbf", "reliability_at"]


@dataclass(frozen=True)
class Reliability:
    """One reliability result with the assumption it rests on."""

    value: Decimal
    unit: str
    method: str
    assumption_ar: str

    def to_dict(self) -> dict[str, Any]:
        """Canonical, JSON-safe form."""
        return {
            "value": str(self.value),
            "unit": self.unit,
            "method": self.method,
            "assumption_ar": self.assumption_ar,
        }


def _dec(value: object, name: str) -> Decimal:
    if isinstance(value, Decimal):
        return value
    if isinstance(value, float):
        raise ValueError(f"{name} is a float; pass a str or Decimal")  # noqa: TRY004 - one error type for bad amounts
    return Decimal(str(value))


def mtbf(intervals: Sequence[str | Decimal], *, places: int = 4) -> Reliability:
    """Mean time between failures: total time over the number of failures.

    ``intervals`` are the observed times between successive failures, in hours.
    A non-positive interval is refused because it would make the mean a lie.
    """
    if not intervals:
        raise ValueError("no failure intervals given")
    values = [_dec(value, "interval") for value in intervals]
    for value in values:
        if value <= Decimal("0"):
            raise ValueError("a failure interval must be positive")
    total = sum(values, Decimal("0"))
    mean = (total / Decimal(len(values))).quantize(Decimal(1).scaleb(-places))
    return Reliability(
        value=mean,
        unit="hour",
        method="total time / number of failures",
        assumption_ar="الفواصل مرصودة فعليًا، ومعدل الفشل ثابت داخل الفترة",
    )


def reliability_at(
    time: str | Decimal, *, mtbf_hours: str | Decimal, places: int = 6
) -> Reliability:
    """Exponential reliability R(t) = exp(-t / MTBF)."""
    t = _dec(time, "time")
    mean = _dec(mtbf_hours, "mtbf_hours")
    if t < Decimal("0"):
        raise ValueError("time cannot be negative")
    if mean <= Decimal("0"):
        raise ValueError("mtbf must be positive")
    value = (-(t / mean)).exp().quantize(Decimal(1).scaleb(-places))
    return Reliability(
        value=value,
        unit="probability",
        method="R(t) = exp(-t / MTBF)",
        assumption_ar="توزيع أسي: معدل فشل ثابت، وهو افتراض لا يُختبر من هذه البيانات وحدها",
    )


def availability(
    *, mtbf_hours: str | Decimal, mttr_hours: str | Decimal, places: int = 6
) -> Reliability:
    """Inherent availability A = MTBF / (MTBF + MTTR)."""
    mean = _dec(mtbf_hours, "mtbf_hours")
    repair = _dec(mttr_hours, "mttr_hours")
    if mean <= Decimal("0") or repair < Decimal("0"):
        raise ValueError("mtbf must be positive and mttr cannot be negative")
    value = (mean / (mean + repair)).quantize(Decimal(1).scaleb(-places))
    return Reliability(
        value=value,
        unit="probability",
        method="A = MTBF / (MTBF + MTTR)",
        assumption_ar="الجاهزية الكامنة: لا تحسب انتظار قطع الغيار ولا زمن الاكتشاف",
    )
