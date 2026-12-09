"""Statistical process control from a published constants table.

The constants (A2, D3, D4, d2, c4) are read from a downloaded table, never
computed from memory, and each row keeps the two documents it was checked
against. The identity A2 = 3 / (d2 * sqrt(n)) is checked here so a table row
that contradicts the formula is caught instead of used.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any

__all__ = [
    "Capability",
    "ChartLimits",
    "RuleHit",
    "SpcError",
    "SpcTable",
    "capability",
    "load_table",
    "western_electric",
]

# How far the table's A2 may sit from 3/(d2*sqrt(n)) before the row is refused.
A2_TOLERANCE = Decimal("0.001")
SHA256_HEX_LENGTH = 64


class SpcError(ValueError):
    """Raised when a constant is missing or a row contradicts its formula."""


@dataclass(frozen=True)
class ChartLimits:
    """Control limits for one subgroup size."""

    n: int
    centre: Decimal
    upper: Decimal
    lower: Decimal
    constant: str
    citation: str

    def to_dict(self) -> dict[str, Any]:
        """Canonical, JSON-safe form."""
        return {
            "n": self.n,
            "centre": str(self.centre),
            "upper": str(self.upper),
            "lower": str(self.lower),
            "constant": self.constant,
            "citation": self.citation,
        }


class SpcTable:
    """Constants per subgroup size, with their sources."""

    def __init__(
        self, rows: Sequence[Mapping[str, Any]], sources: Mapping[str, Mapping[str, Any]]
    ) -> None:
        """Index the rows by subgroup size, refusing a duplicate size."""
        self._rows: dict[int, dict[str, Any]] = {}
        for row in rows:
            n = int(row["n"])
            if n in self._rows:
                raise SpcError(f"two rows for subgroup size {n}")
            self._rows[n] = dict(row)
        self.sources = dict(sources)
        self._check_a2_identity()

    def _check_a2_identity(self) -> None:
        for n, row in self._rows.items():
            expected = Decimal(3) / (Decimal(str(row["d2"])) * Decimal(n).sqrt())
            if abs(expected - Decimal(str(row["A2"]))) > A2_TOLERANCE:
                raise SpcError(
                    f"row n={n}: A2 {row['A2']} contradicts 3/(d2*sqrt(n)) = {expected:.6f}"
                )

    @property
    def sizes(self) -> tuple[int, ...]:
        """The subgroup sizes the table covers."""
        return tuple(sorted(self._rows))

    def constant(self, n: int, name: str) -> Decimal:
        """One constant for one subgroup size, refusing a size or name it lacks."""
        if n not in self._rows:
            raise SpcError(
                f"no constants for subgroup size {n}; covered: {self.sizes[0]}..{self.sizes[-1]}"
            )
        if name not in self._rows[n]:
            raise SpcError(f"constant {name!r} is not in the table")
        return Decimal(str(self._rows[n][name]))

    def xbar_r_limits(
        self, n: int, *, xbar: str | Decimal, rbar: str | Decimal
    ) -> dict[str, ChartLimits]:
        """X-bar and R chart limits from the table's A2, D3 and D4."""
        centre = Decimal(str(xbar))
        mean_r = Decimal(str(rbar))
        a2 = self.constant(n, "A2")
        d3 = self.constant(n, "D3")
        d4 = self.constant(n, "D4")
        citation = f"constants table, n={n}"
        return {
            "xbar": ChartLimits(
                n=n,
                centre=centre,
                upper=centre + a2 * mean_r,
                lower=centre - a2 * mean_r,
                constant="A2",
                citation=citation,
            ),
            "r": ChartLimits(
                n=n,
                centre=mean_r,
                upper=d4 * mean_r,
                lower=d3 * mean_r,
                constant="D3/D4",
                citation=citation,
            ),
        }


@dataclass(frozen=True)
class Capability:
    """Process capability from the within-subgroup sigma, with both indexes."""

    n: int
    mean: Decimal
    sigma: Decimal
    upper_specification: Decimal
    lower_specification: Decimal
    cp: Decimal
    cpk: Decimal

    def to_dict(self) -> dict[str, Any]:
        """Canonical, JSON-safe form."""
        return {
            "n": self.n,
            "mean": str(self.mean),
            "sigma": str(self.sigma),
            "upper_specification": str(self.upper_specification),
            "lower_specification": str(self.lower_specification),
            "cp": str(self.cp),
            "cpk": str(self.cpk),
        }


def capability(
    table: SpcTable,
    n: int,
    *,
    mean: str | Decimal,
    rbar: str | Decimal,
    upper_specification: str | Decimal,
    lower_specification: str | Decimal,
    places: int = 4,
) -> Capability:
    """Cp and Cpk, with sigma estimated as R-bar over the table's d2.

    Sigma comes from the published d2 for this subgroup size, so the index is
    reproducible from the same table as the control limits. An inverted
    specification or a zero spread is refused: neither carries a capability.
    """
    centre = Decimal(str(mean))
    mean_range = Decimal(str(rbar))
    upper = Decimal(str(upper_specification))
    lower = Decimal(str(lower_specification))
    if upper <= lower:
        raise SpcError("the upper specification must sit above the lower one")
    if mean_range <= Decimal("0"):
        raise SpcError("a zero or negative mean range gives no sigma to divide by")
    d2 = table.constant(n, "d2")
    sigma = mean_range / d2
    quantum = Decimal(1).scaleb(-places)
    cp = ((upper - lower) / (Decimal(6) * sigma)).quantize(quantum, rounding=ROUND_HALF_UP)
    cpk = (min(upper - centre, centre - lower) / (Decimal(3) * sigma)).quantize(
        quantum, rounding=ROUND_HALF_UP
    )
    return Capability(
        n=n,
        mean=centre,
        sigma=sigma.quantize(quantum, rounding=ROUND_HALF_UP),
        upper_specification=upper,
        lower_specification=lower,
        cp=cp,
        cpk=cpk,
    )


@dataclass(frozen=True)
class RuleHit:
    """One Western Electric rule triggered, at the point that completed it."""

    rule: int
    name: str
    index: int

    def to_dict(self) -> dict[str, Any]:
        """Canonical, JSON-safe form."""
        return {"rule": self.rule, "name": self.name, "index": self.index}


def _window_hits(
    points: Sequence[Decimal],
    *,
    centre: Decimal,
    sigma: Decimal,
    rule: int,
    name: str,
    window: int,
    needed: int,
    above: Decimal,
) -> list[RuleHit]:
    """A rule that fires when ``needed`` of the last ``window`` points exceed a band."""
    hits: list[RuleHit] = []
    for index in range(window - 1, len(points)):
        chunk = points[index - window + 1 : index + 1]
        high = sum(1 for point in chunk if point - centre > above * sigma)
        low = sum(1 for point in chunk if centre - point > above * sigma)
        if max(high, low) >= needed:
            hits.append(RuleHit(rule=rule, name=name, index=index))
    return hits


def western_electric(  # noqa: PLR0912 - one block per published rule
    points: Sequence[str | Decimal],
    *,
    centre: str | Decimal,
    sigma: str | Decimal,
) -> tuple[RuleHit, ...]:
    """The eight Western Electric rules over a series of subgroup statistics.

    Each rule is the published pattern, applied to the same centre line and
    sigma the control chart uses. A hit names the rule and the index of the
    point that completed the pattern, so a reader can see where to look.
    """
    if not points:
        raise SpcError("no points to test")
    centre_line = Decimal(str(centre))
    spread = Decimal(str(sigma))
    if spread <= Decimal("0"):
        raise SpcError("a zero or negative sigma gives no band to test")
    series = [Decimal(str(point)) for point in points]
    hits: list[RuleHit] = []
    for index, point in enumerate(series):
        if abs(point - centre_line) > Decimal(3) * spread:
            hits.append(RuleHit(rule=1, name="beyond_3_sigma", index=index))
    for index in range(8, len(series)):
        chunk = series[index - 8 : index + 1]
        if all(point > centre_line for point in chunk):
            hits.append(RuleHit(rule=2, name="nine_above_centre", index=index))
        elif all(point < centre_line for point in chunk):
            hits.append(RuleHit(rule=2, name="nine_below_centre", index=index))
    for index in range(5, len(series)):
        chunk = series[index - 5 : index + 1]
        rising = all(chunk[position] < chunk[position + 1] for position in range(5))
        falling = all(chunk[position] > chunk[position + 1] for position in range(5))
        if rising:
            hits.append(RuleHit(rule=3, name="six_rising", index=index))
        elif falling:
            hits.append(RuleHit(rule=3, name="six_falling", index=index))
    for index in range(13, len(series)):
        chunk = series[index - 13 : index + 1]
        changes = [chunk[position + 1] - chunk[position] for position in range(13)]
        alternating = all(
            (changes[position] > 0) != (changes[position + 1] > 0) for position in range(12)
        )
        if alternating:
            hits.append(RuleHit(rule=4, name="fourteen_alternating", index=index))
    hits.extend(
        _window_hits(
            series,
            centre=centre_line,
            sigma=spread,
            rule=5,
            name="two_of_three_beyond_2_sigma",
            window=3,
            needed=2,
            above=Decimal(2),
        )
    )
    hits.extend(
        _window_hits(
            series,
            centre=centre_line,
            sigma=spread,
            rule=6,
            name="four_of_five_beyond_1_sigma",
            window=5,
            needed=4,
            above=Decimal(1),
        )
    )
    for index in range(14, len(series)):
        chunk = series[index - 14 : index + 1]
        if all(abs(point - centre_line) < spread for point in chunk):
            hits.append(RuleHit(rule=7, name="fifteen_within_1_sigma", index=index))
    for index in range(7, len(series)):
        chunk = series[index - 7 : index + 1]
        if all(abs(point - centre_line) > spread for point in chunk):
            hits.append(RuleHit(rule=8, name="eight_beyond_1_sigma", index=index))
    return tuple(sorted(hits, key=lambda hit: (hit.index, hit.rule)))


def load_table(path: str | Path) -> SpcTable:
    """Read the constants table, refusing one that cannot name its sources."""
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    sources = {str(source["id"]): source for source in raw.get("sources") or ()}
    if not sources:
        raise SpcError("the constants table carries no sources")
    for source in sources.values():
        if len(str(source.get("document_sha256", ""))) != SHA256_HEX_LENGTH:
            raise SpcError(f"source {source.get('id')} has no document hash")
    return SpcTable(raw.get("constants") or (), sources)
