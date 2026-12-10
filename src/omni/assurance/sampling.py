"""Sampling: MUS/PPS, attribute, stratified and random, with the method recorded.

Every sample carries the method, the seed and the size it was drawn with, so the
same sample can be drawn again. Evaluation returns the point estimate and an
upper limit computed from the Poisson distribution (the reliability factors the
audit literature publishes: 3.00 for no errors at 95% confidence, 4.75 for one,
6.30 for two, and 2.31 for none at 90%).

Published reference for those factors: AICPA Audit Guide "Audit Sampling",
Appendix C, Monetary Unit Sampling Tables, and the Poisson derivation restated in
public calculators (coraa.ai MUS calculator). The values are compared in the tests.
"""

from __future__ import annotations

import json
import math
import random
from collections.abc import Sequence
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from hashlib import sha256
from typing import Any

from omni.analysis.stats import beta_inc

#: A Poisson upper limit is found by bisection inside this bracket.
_UPPER_BRACKET = 200.0
#: Bisection stops when the bracket is narrower than this.
_TOLERANCE = 1e-10
#: A bisection that has not converged by this many steps is a bug, not a slow case.
_MAX_ITERATIONS = 200
#: Default confidence for audit sampling.
DEFAULT_CONFIDENCE = 0.95


@dataclass(frozen=True, slots=True)
class Sample:
    """A drawn sample with the method and seed that produced it."""

    method: str
    size: int
    seed: int
    indexes: tuple[int, ...] = field(default_factory=tuple)

    def to_dict(self) -> dict[str, Any]:
        """A JSON-ready view."""
        return {
            "method": self.method,
            "size": self.size,
            "seed": self.seed,
            "indexes": list(self.indexes),
        }

    def fingerprint(self) -> str:
        """The SHA-256 of the canonical JSON, so two runs can be compared."""
        payload = json.dumps(self.to_dict(), sort_keys=True, separators=(",", ":"))
        return sha256(payload.encode("utf-8")).hexdigest()


def poisson_cdf(errors: int, mean: float) -> float:
    """P(X <= errors) for a Poisson variable with the given mean.

    Summed term by term rather than through the incomplete gamma function: the
    error counts here are small, the sum is exact enough for the published factors,
    and it cannot loop the way a continued fraction can.
    """
    if mean <= 0:
        return 1.0
    term = math.exp(-mean)
    total = term
    for index in range(1, errors + 1):
        term *= mean / index
        total += term
    return min(1.0, total)


def reliability_factor(errors: int, confidence: float = DEFAULT_CONFIDENCE) -> float:
    """The Poisson reliability factor: the mean whose tail leaves ``1 - confidence``.

    This is the number the published MUS tables print, and it is solved here rather
    than copied, then compared with the printed values in the tests.
    """
    if errors < 0:
        raise ValueError("error count cannot be negative")
    if not 0 < confidence < 1:
        raise ValueError("confidence must be between zero and one")
    risk = 1.0 - confidence
    low, high = 0.0, _UPPER_BRACKET
    while poisson_cdf(errors, high) > risk:
        high *= 2
    for _ in range(_MAX_ITERATIONS):
        if high - low <= _TOLERANCE:
            break
        middle = (low + high) / 2
        if poisson_cdf(errors, middle) > risk:
            low = middle
        else:
            high = middle
    return (low + high) / 2


def random_sample(size: int, population: int, *, seed: int) -> Sample:
    """A simple random sample without replacement, drawn with a recorded seed."""
    if size < 0 or size > population:
        raise ValueError("sample size must be between zero and the population")
    generator = random.Random(seed)  # noqa: S311 - reproducibility needs a plain PRNG
    indexes = tuple(sorted(generator.sample(range(population), size)))
    return Sample(method="random", size=size, seed=seed, indexes=indexes)


def mus_sample(amounts: Sequence[Any], size: int, *, seed: int) -> Sample:
    """Monetary-unit (probability proportional to size) selection.

    Each monetary unit has an equal chance: the cumulative book values form one
    line, the line is cut into ``size`` equal intervals, and one random point is
    taken in each interval. An item larger than the interval can be selected more
    than once, which is why indexes may repeat.
    """
    values = []
    for amount in amounts:
        try:
            values.append(Decimal(str(amount)).copy_abs())
        except (InvalidOperation, ValueError):
            values.append(Decimal("0"))
    total = sum(values, Decimal("0"))
    if total <= 0:
        raise ValueError("the population has no monetary value")
    if size < 1:
        raise ValueError("sample size must be at least one")
    interval = total / size
    generator = random.Random(seed)  # noqa: S311 - reproducibility needs a plain PRNG
    bounds = []
    running = Decimal("0")
    for value in values:
        running += value
        bounds.append(running)
    indexes = []
    for step in range(size):
        point = interval * step + Decimal(str(generator.random())) * interval
        for index, bound in enumerate(bounds):
            if point <= bound:
                indexes.append(index)
                break
    return Sample(method="mus", size=size, seed=seed, indexes=tuple(sorted(indexes)))


def stratified_sample(
    strata: dict[str, Sequence[Any]], sizes: dict[str, int], *, seed: int
) -> dict[str, Sample]:
    """Draw a separate random sample inside each stratum."""
    out: dict[str, Sample] = {}
    for name, members in strata.items():
        requested = sizes.get(name, 0)
        out[name] = random_sample(requested, len(members), seed=seed + hash(name) % 1000)
    return out


def attribute_upper_limit(
    errors: int, sample_size: int, confidence: float = DEFAULT_CONFIDENCE
) -> float:
    """The one-sided Clopper-Pearson upper limit for an error rate."""
    if sample_size < 1:
        raise ValueError("sample size must be at least one")
    if not 0 <= errors <= sample_size:
        raise ValueError("errors must be between zero and the sample size")
    if not 0 < confidence < 1:
        raise ValueError("confidence must be between zero and one")
    if errors == sample_size:
        return 1.0
    # The upper limit is the rate whose binomial tail at ``errors`` equals the
    # risk, not the confidence: P(X <= errors | p) = 1 - confidence.
    target = 1.0 - confidence
    low, high = 0.0, 1.0
    for _ in range(_MAX_ITERATIONS):
        if high - low <= _TOLERANCE:
            break
        middle = (low + high) / 2
        # P(X <= errors) with p = middle is I_{1-p}(n - errors, errors + 1).
        cumulative = beta_inc(sample_size - errors, errors + 1, 1.0 - middle)
        if cumulative > target:
            low = middle
        else:
            high = middle
    return (low + high) / 2


def mus_upper_limit(
    taints: Sequence[float], interval: Any, confidence: float = DEFAULT_CONFIDENCE
) -> dict[str, float]:
    """The Stringer bound: interval times the reliability factors of the taints.

    With no errors the bound is the interval times the zero-error factor. Each
    additional error adds its tainting share of the next factor minus the previous
    one, with the taints sorted from largest to smallest.
    """
    ordered = sorted((abs(float(taint)) for taint in taints), reverse=True)
    factor = reliability_factor(0, confidence)
    total = factor
    previous = factor
    for index, taint in enumerate(ordered, start=1):
        current = reliability_factor(index, confidence)
        total += (current - previous) * taint
        previous = current
    return {
        "interval": float(Decimal(str(interval))),
        "errors": float(len(ordered)),
        "factor": round(factor, 6),
        "upper_limit": round(float(Decimal(str(interval))) * total, 2),
        "projected_misstatement": round(float(Decimal(str(interval))) * sum(ordered), 2),
    }
