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
from decimal import Decimal
from typing import Any, Literal

from omni.analysis.stats import mean, quantile, stdev
from omni.branding.money import number_text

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
class Detection:
    """One detector's outcome: what it flagged, and whether it could measure at all.

    ``measurable`` is the difference between "nothing here is unusual" and "this
    column has no scale to judge by". A constant column, or one where more than half
    the values are identical, cannot support a z-score or a modified z-score, and a
    reviewer reading "no anomalies" from that is being reassured by a measurement
    that never happened.
    """

    method: Method
    flags: tuple[Anomaly, ...] = ()
    measurable: bool = True
    reason: str = ""

    def to_dict(self) -> dict[str, Any]:
        """A JSON-ready view."""
        return {
            "method": self.method,
            "measurable": self.measurable,
            "reason": self.reason,
            "flags": [flag.to_dict() for flag in self.flags],
        }


@dataclass(frozen=True, slots=True)
class Anomaly:
    """One flagged observation and the number that flagged it."""

    index: int
    value: float | Decimal
    method: Method
    score: float
    reason: str

    def to_dict(self) -> dict[str, Any]:
        """A JSON-ready view."""
        return {
            "index": self.index,
            "value": str(self.value) if isinstance(self.value, Decimal) else self.value,
            "method": self.method,
            "score": round(self.score, 6),
            "reason": self.reason,
        }


def _figure(value: float) -> str:
    """A number inside a finding's text, written the way the program writes numbers.

    ``:g`` put an amount of 9,000,000.00 into a finding as ``9e+06`` and a mean of
    1,604,360.5 as ``1.60436e+06``: a reader cannot check either against the column.
    The program's own number rule groups the thousands and drops the exponent, and a
    finding that quotes a figure has to quote it in the shape the reader saw.
    """
    return number_text(value)


def z_score_flags(values: Sequence[float], *, limit: float = Z_LIMIT) -> tuple[Anomaly, ...]:
    """Flag values whose distance from the mean exceeds the limit in standard deviations."""
    original = list(values)
    series = [float(value) for value in original]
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
                    original[index],
                    "z_score",
                    score,
                    f"value {_figure(value)} is {abs(score):.2f} standard deviations "
                    f"from the mean {_figure(average)}",
                )
            )
    return tuple(out)


def mad_scale(values: Sequence[float]) -> tuple[float, float]:
    """The median and the median absolute deviation the modified z-score divides by."""
    series = [float(value) for value in values]
    if len(series) < MIN_Z_POINTS:
        raise ValueError("a modified z-score needs at least three observations")
    median = quantile(series, 0.5)
    mad = quantile([abs(value - median) for value in series], 0.5)
    return median, mad


def modified_z_detection(values: Sequence[float], *, limit: float = MODIFIED_Z_LIMIT) -> Detection:
    """The modified z-score with the reason it could not measure, when it could not.

    When the median absolute deviation is zero more than half the values sit on the
    median, so the score has no denominator. Returning nothing then reads as "this
    column is clean", which is a claim nobody made; instead every value that differs
    from the median is listed, and the detection says the scale was degenerate.
    """
    original = list(values)
    series = [float(value) for value in original]
    median, mad = mad_scale(series)
    if mad == 0:
        different = [
            Anomaly(
                index,
                original[index],
                "modified_z_score",
                abs(value - median),
                f"value {_figure(value)} differs from the median {_figure(median)}; "
                f"the median absolute "
                f"deviation is zero because more than half the values are identical, so the "
                f"modified z-score cannot be computed and every value off the median is listed",
            )
            for index, value in enumerate(series)
            if value != median
        ]
        reason = (
            f"the median absolute deviation is zero: more than half of the {len(series)} values "
            f"equal the median {_figure(median)}, so a modified z-score cannot be computed"
        )
        return Detection("modified_z_score", tuple(different), False, reason)
    out = []
    for index, value in enumerate(series):
        score = 0.6745 * (value - median) / mad
        if abs(score) >= limit:
            out.append(
                Anomaly(
                    index,
                    original[index],
                    "modified_z_score",
                    score,
                    f"value {_figure(value)} has a modified z-score of {score:.2f} "
                    f"against median {_figure(median)}",
                )
            )
    return Detection("modified_z_score", tuple(out), True, "")


def modified_z_flags(
    values: Sequence[float], *, limit: float = MODIFIED_Z_LIMIT
) -> tuple[Anomaly, ...]:
    """Flag values by the median absolute deviation, which a single outlier cannot move.

    A column with no deviation to divide by is not clean: the flags it returns are
    every value off the median, and :func:`modified_z_detection` carries the reason.
    """
    return modified_z_detection(values, limit=limit).flags


def iqr_flags(
    values: Sequence[float], *, multiplier: float = IQR_MULTIPLIER
) -> tuple[Anomaly, ...]:
    """Flag values outside Tukey's fences on the interquartile range."""
    original = list(values)
    series = [float(value) for value in original]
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
                    original[index],
                    "iqr_fence",
                    distance / spread if spread else math.inf,
                    f"value {_figure(value)} is {_figure(distance)} outside the fence "
                    f"[{_figure(low)}, {_figure(high)}]",
                )
            )
    return tuple(out)


def detect_all(
    values: Sequence[float],
    *,
    methods: Sequence[Method] = ("z_score", "modified_z_score", "iqr_fence"),
) -> tuple[Detection, ...]:
    """Run the requested detectors, each with whether it could measure at all."""
    out: list[Detection] = []
    for method in methods:
        if method == "z_score":
            out.append(_z_score_detection(values))
        elif method == "modified_z_score":
            out.append(modified_z_detection(values))
        elif method == "iqr_fence":
            out.append(_iqr_detection(values))
        else:
            raise ValueError(f"unknown method {method!r}")
    return tuple(out)


def _z_score_detection(values: Sequence[float]) -> Detection:
    """The z-score detector with the degenerate-spread reason attached."""
    series = [float(value) for value in values]
    flags = z_score_flags(series)
    if stdev(series) == 0:
        return Detection(
            "z_score",
            flags,
            False,
            f"every one of the {len(series)} values is identical, so there is no spread to "
            f"measure a distance in",
        )
    return Detection("z_score", flags, True, "")


def _iqr_detection(values: Sequence[float]) -> Detection:
    """The fence detector with the degenerate-spread reason attached."""
    series = [float(value) for value in values]
    flags = iqr_flags(series)
    spread = quantile(series, 0.75) - quantile(series, 0.25)
    if spread == 0:
        return Detection(
            "iqr_fence",
            flags,
            False,
            "the interquartile range is zero, so the fences sit on the quartiles and any "
            "value off them is listed rather than scored",
        )
    return Detection("iqr_fence", flags, True, "")


def detect(
    values: Sequence[float],
    *,
    methods: Sequence[Method] = ("z_score", "modified_z_score", "iqr_fence"),
) -> tuple[Anomaly, ...]:
    """Run the requested detectors and merge their findings by index.

    Use :func:`detect_all` when the caller needs to tell a clean column from one no
    detector could measure.
    """
    found: dict[int, Anomaly] = {}
    for detection in detect_all(values, methods=methods):
        for anomaly in detection.flags:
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
            detection = detect_all(values, methods=(method,))[0]
        except ValueError as error:
            results["by_method"][method] = {"detected": 0, "rate": 0.0, "note": str(error)}
            continue
        flags = detection.flags
        caught = {anomaly.index for anomaly in flags} & planted_indices
        results["by_method"][method] = {
            "detected": len(caught),
            "rate": round(len(caught) / len(planted_indices), 4) if planted_indices else 0.0,
            "false_positives": len({a.index for a in flags} - planted_indices),
            "measurable": detection.measurable,
            "note": detection.reason,
        }
    merged = {anomaly.index for anomaly in detect(values)} & planted_indices
    results["merged"] = {
        "detected": len(merged),
        "rate": round(len(merged) / len(planted_indices), 4) if planted_indices else 0.0,
    }
    results["clean"] = len(clean)
    return results
