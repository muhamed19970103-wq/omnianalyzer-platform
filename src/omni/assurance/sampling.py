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
from dataclasses import dataclass, field, replace
from decimal import Decimal, InvalidOperation
from hashlib import sha256
from typing import Any

from omni.analysis.stats import beta_inc, normal_ppf

#: A Poisson upper limit is found by bisection inside this bracket.
_UPPER_BRACKET = 200.0
#: Bisection stops when the bracket is narrower than this.
_TOLERANCE = 1e-10
#: A bisection that has not converged by this many steps is a bug, not a slow case.
_MAX_ITERATIONS = 200
#: Default confidence for audit sampling.
DEFAULT_CONFIDENCE = 0.95
#: Money is projected to the cent.
CENT = Decimal("0.01")
#: A stratum needs a variance, so at least two audited items.
MIN_PROJECTION_ITEMS = 2
#: How a stratum's number was reached, named in the report so it can be explained.
METHOD_MEAN_PER_UNIT = "mean-per-unit"
METHOD_FULL_AUDIT = "full-audit"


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


def stratum_seed(seed: int, name: str) -> int:
    """The seed a named stratum is drawn with, the same number in every process.

    This used to be ``seed + hash(name) % 1000``, and ``hash()`` on a string is
    salted per process: the same seed drew a different sample in every run, so a
    documented seed could not reproduce the sample it named. The digest of the
    name and the seed is the same everywhere.
    """
    digest = sha256(f"{seed}:{name}".encode()).digest()
    return int.from_bytes(digest[:4], "big")


def stratified_sample(
    strata: dict[str, Sequence[Any]], sizes: dict[str, int], *, seed: int
) -> dict[str, Sample]:
    """Draw a separate random sample inside each stratum.

    Each stratum's own seed is :func:`stratum_seed` of the caller's seed and the
    stratum's name, and it is the seed recorded on the sample, so the sample can
    be drawn again from what the report prints.
    """
    out: dict[str, Sample] = {}
    for name, members in strata.items():
        requested = sizes.get(name, 0)
        out[name] = random_sample(requested, len(members), seed=stratum_seed(seed, name))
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


@dataclass(frozen=True, slots=True)
class StratumSample:
    """One stratum's sample: its size, the population it stands for, and its errors.

    ``misstatements`` holds one signed number per sampled item: the difference
    between the audited amount and the book amount, in money. Keeping the items
    rather than their total is what makes a standard error computable; a total alone
    cannot say how spread out the errors were.
    """

    name: str
    population_items: int
    misstatements: tuple[Decimal, ...]

    @property
    def sample_items(self) -> int:
        """How many items were audited."""
        return len(self.misstatements)


@dataclass(frozen=True, slots=True)
class StratumProjection:
    """What one stratum's sample says about the whole stratum."""

    name: str
    population_items: int
    sample_items: int
    mean_misstatement: Decimal
    projected_misstatement: Decimal
    standard_error: Decimal
    lower: Decimal
    upper: Decimal
    method: str = METHOD_MEAN_PER_UNIT

    def to_dict(self) -> dict[str, Any]:
        """A JSON-ready view."""
        return {
            "name": self.name,
            "population_items": self.population_items,
            "sample_items": self.sample_items,
            "method": self.method,
            "mean_misstatement": format(self.mean_misstatement, "f"),
            "projected_misstatement": format(self.projected_misstatement, "f"),
            "standard_error": format(self.standard_error, "f"),
            "lower": format(self.lower, "f"),
            "upper": format(self.upper, "f"),
        }


@dataclass(frozen=True, slots=True)
class ProjectionReport:
    """The projection of every stratum, and the total with its own interval."""

    confidence: float
    strata: tuple[StratumProjection, ...]
    projected_misstatement: Decimal
    lower: Decimal
    upper: Decimal
    basis: tuple[str, ...] = ()
    notes: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        """A JSON-ready view."""
        return {
            "confidence": self.confidence,
            "basis": list(self.basis),
            "projected_misstatement": format(self.projected_misstatement, "f"),
            "lower": format(self.lower, "f"),
            "upper": format(self.upper, "f"),
            "strata": [stratum.to_dict() for stratum in self.strata],
            "notes": list(self.notes),
        }


def _basis_line(name: str, method: str, count: int, items: int) -> str:
    """One line per stratum saying which number was reached how."""
    if method == METHOD_FULL_AUDIT:
        return (
            f"stratum {name!r}: audited in full ({count} of {items} items), "
            "so its projection is the audited total with no sampling error"
        )
    return (
        f"stratum {name!r}: mean-per-unit projection, the mean audited error per item "
        f"times {items} items, from {count} audited items with a finite-population "
        "correction on the standard error"
    )


def project_strata(
    strata: Sequence[StratumSample], *, confidence: float = DEFAULT_CONFIDENCE
) -> ProjectionReport:
    """Project each stratum's sample errors onto its population, and combine them.

    Mean-per-unit projection: the mean error per audited item times the number of
    items in the stratum, with a finite-population correction on the standard error.
    The strata are independent samples, so the combined interval is the sum of the
    projections plus or minus the z of the confidence times the square root of the
    summed variances. Money stays ``Decimal`` to the cent; only the standard error
    goes through a square root, because it is a spread and not an amount.
    """
    if not 0 < confidence < 1:
        raise ValueError("confidence must be between zero and one")
    if not strata:
        raise ValueError("a projection needs at least one stratum")
    z = normal_ppf(1.0 - (1.0 - confidence) / 2.0)
    projections: list[StratumProjection] = []
    variance_total = 0.0
    total = Decimal("0")
    notes: list[str] = []
    basis: list[str] = []
    for stratum in strata:
        if stratum.population_items < 1:
            raise ValueError(f"stratum {stratum.name!r} has no population")
        if stratum.sample_items < MIN_PROJECTION_ITEMS:
            raise ValueError(f"stratum {stratum.name!r} needs at least two audited items")
        if stratum.sample_items > stratum.population_items:
            raise ValueError(f"stratum {stratum.name!r} sampled more items than it holds")
        values = [float(value) for value in stratum.misstatements]
        count = len(values)
        average = math.fsum(values) / count
        variance = math.fsum((value - average) ** 2 for value in values) / (count - 1)
        items = stratum.population_items
        standard_error = items * math.sqrt((1.0 - count / items) * variance / count)
        mean_misstatement = Decimal(str(average))
        projected = mean_misstatement * items
        error = Decimal(str(standard_error))
        total += projected
        variance_total += standard_error**2
        projections.append(
            StratumProjection(
                name=stratum.name,
                population_items=items,
                sample_items=count,
                mean_misstatement=mean_misstatement.quantize(CENT),
                projected_misstatement=projected.quantize(CENT),
                standard_error=error.quantize(CENT),
                lower=(projected - Decimal(str(z)) * error).quantize(CENT),
                upper=(projected + Decimal(str(z)) * error).quantize(CENT),
            )
        )
        method = METHOD_FULL_AUDIT if count == items else METHOD_MEAN_PER_UNIT
        projections[-1] = replace(projections[-1], method=method)
        basis.append(_basis_line(stratum.name, method, count, items))
        if count == items:
            notes.append(
                f"stratum {stratum.name!r} was audited in full, so it adds no sampling error"
            )
    combined = Decimal(str(z * math.sqrt(variance_total)))
    return ProjectionReport(
        confidence=confidence,
        strata=tuple(projections),
        projected_misstatement=total.quantize(CENT),
        lower=(total - combined).quantize(CENT),
        upper=(total + combined).quantize(CENT),
        basis=tuple(basis),
        notes=tuple(notes),
    )
