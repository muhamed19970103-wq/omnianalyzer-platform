"""Explainable anomaly detection.

Three detectors, each with a written reason: a z-score against the mean, a
modified z-score against the median absolute deviation, and Tukey's fences on the
interquartile range. Every detector reports the number that made it fire, so a
flagged row can be defended in a working paper instead of trusted.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Literal

from omni.analysis.stats import mean, quantile, stdev

Method = Literal["z_score", "modified_z_score", "iqr_fence"]

#: A z-score at or beyond this absolute value is reported.
Z_LIMIT = 3.0
#: The modified z-score limit from Iglewicz and Hoaglin.
MODIFIED_Z_LIMIT = 3.5
#: Tukey's fence multiplier on the interquartile range.
IQR_MULTIPLIER = 1.5
#: A z-score needs a mean and a spread, so at least three observations.
MIN_Z_POINTS = 3
#: Tukey's fences need quartiles, so at least four observations.
MIN_FENCE_POINTS = 4


@dataclass(frozen=True, slots=True)
class Anomaly:
    """One flagged observation and the number that flagged it."""

    index: int
    value: float
    method: Method
    score: float
    reason: str

    def to_dict(self) -> dict[str, Any]:
        """A JSON-ready view."""
        return {
            "index": self.index,
            "value": self.value,
            "method": self.method,
            "score": round(self.score, 6),
            "reason": self.reason,
        }


def z_score_flags(values: Sequence[float], *, limit: float = Z_LIMIT) -> tuple[Anomaly, ...]:
    """Flag values whose distance from the mean exceeds the limit in standard deviations."""
    series = [float(value) for value in values]
    if len(series) < MIN_Z_POINTS:
        raise ValueError("a z-score needs at least three observations")
    average = mean(series)
    deviation = stdev(series)
    if deviation == 0:
        return ()
    out = []
    for index, value in enumerate(series):
        score = (value - average) / deviation
        if abs(score) >= limit:
            out.append(
                Anomaly(
                    index,
                    value,
                    "z_score",
                    score,
                    f"value {value:g} is {abs(score):.2f} standard deviations "
                    f"from the mean {average:g}",
                )
            )
    return tuple(out)


def modified_z_flags(
    values: Sequence[float], *, limit: float = MODIFIED_Z_LIMIT
) -> tuple[Anomaly, ...]:
    """Flag values by the median absolute deviation, which a single outlier cannot move."""
    series = [float(value) for value in values]
    if len(series) < MIN_Z_POINTS:
        raise ValueError("a modified z-score needs at least three observations")
    median = quantile(series, 0.5)
    deviations = [abs(value - median) for value in series]
    mad = quantile(deviations, 0.5)
    if mad == 0:
        return ()
    out = []
    for index, value in enumerate(series):
        score = 0.6745 * (value - median) / mad
        if abs(score) >= limit:
            out.append(
                Anomaly(
                    index,
                    value,
                    "modified_z_score",
                    score,
                    f"value {value:g} has a modified z-score of {score:.2f} "
                    f"against median {median:g}",
                )
            )
    return tuple(out)


def iqr_flags(
    values: Sequence[float], *, multiplier: float = IQR_MULTIPLIER
) -> tuple[Anomaly, ...]:
    """Flag values outside Tukey's fences on the interquartile range."""
    series = [float(value) for value in values]
    if len(series) < MIN_FENCE_POINTS:
        raise ValueError("fences need at least four observations")
    q1 = quantile(series, 0.25)
    q3 = quantile(series, 0.75)
    spread = q3 - q1
    low = q1 - multiplier * spread
    high = q3 + multiplier * spread
    out = []
    for index, value in enumerate(series):
        if value < low or value > high:
            distance = (low - value) if value < low else (value - high)
            out.append(
                Anomaly(
                    index,
                    value,
                    "iqr_fence",
                    distance / spread if spread else math.inf,
                    f"value {value:g} is {distance:g} outside the fence [{low:g}, {high:g}]",
                )
            )
    return tuple(out)


def detect(
    values: Sequence[float],
    *,
    methods: Sequence[Method] = ("z_score", "modified_z_score", "iqr_fence"),
) -> tuple[Anomaly, ...]:
    """Run the requested detectors and merge their findings by index."""
    found: dict[int, Anomaly] = {}
    for method in methods:
        if method == "z_score":
            results = z_score_flags(values)
        elif method == "modified_z_score":
            results = modified_z_flags(values)
        elif method == "iqr_fence":
            results = iqr_flags(values)
        else:
            raise ValueError(f"unknown method {method!r}")
        for anomaly in results:
            found.setdefault(anomaly.index, anomaly)
    return tuple(found[index] for index in sorted(found))


def measure_detection(
    clean: Sequence[float], planted: dict[int, float], values: Sequence[float]
) -> dict[str, Any]:
    """How many planted anomalies were caught, per method and overall."""
    planted_indices = set(planted)
    results: dict[str, Any] = {"planted": len(planted_indices), "by_method": {}}
    for method in ("z_score", "modified_z_score", "iqr_fence"):
        try:
            flags = detect(values, methods=(method,))
        except ValueError as error:
            results["by_method"][method] = {"detected": 0, "rate": 0.0, "note": str(error)}
            continue
        caught = {anomaly.index for anomaly in flags} & planted_indices
        results["by_method"][method] = {
            "detected": len(caught),
            "rate": round(len(caught) / len(planted_indices), 4) if planted_indices else 0.0,
            "false_positives": len({a.index for a in flags} - planted_indices),
        }
    merged = {anomaly.index for anomaly in detect(values)} & planted_indices
    results["merged"] = {
        "detected": len(merged),
        "rate": round(len(merged) / len(planted_indices), 4) if planted_indices else 0.0,
    }
    results["clean"] = len(clean)
    return results
