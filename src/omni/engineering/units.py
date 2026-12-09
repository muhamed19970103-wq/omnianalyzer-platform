"""Unit-aware conversion from a dated, sourced factor table.

Every factor comes from a line in a downloaded reference, and the line's text
and page travel with it in the table, so a factor can be checked against the
document it came from. An unknown unit is refused, never guessed, and a
temperature below absolute zero is refused rather than converted.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from itertools import pairwise
from pathlib import Path
from typing import Any

__all__ = [
    "ABSOLUTE_ZERO_K",
    "Conversion",
    "UnitError",
    "UnitTable",
    "load_table",
]

ABSOLUTE_ZERO_K = Decimal("0")
SHA256_HEX_LENGTH = 64
_MISSING = "unit is not in the table"


class UnitError(ValueError):
    """Raised when a conversion cannot be made from the table."""


@dataclass(frozen=True)
class Conversion:
    """One factor row: how many ``to`` units one ``from`` unit is."""

    unit_from: str
    unit_to: str
    factor: Decimal
    quantity: str
    citation: str
    source_id: str
    line_text: str = ""

    def to_dict(self) -> dict[str, Any]:
        """Canonical, JSON-safe form, including the source line."""
        return {
            "from": self.unit_from,
            "to": self.unit_to,
            "factor": str(self.factor),
            "quantity": self.quantity,
            "citation": self.citation,
            "source_id": self.source_id,
            "line_text": self.line_text,
        }


class UnitTable:
    """Factors keyed by unit pair, with temperature handled by formula."""

    def __init__(
        self,
        conversions: Iterable[Conversion],
        *,
        temperature_formulas: Iterable[Mapping[str, Any]] = (),
        sources: Mapping[str, Mapping[str, Any]] | None = None,
    ) -> None:
        """Store the factors, refusing two different factors for one pair."""
        self._factors: dict[tuple[str, str], Conversion] = {}
        for item in conversions:
            if item.factor <= ABSOLUTE_ZERO_K:
                raise UnitError(f"factor for {item.unit_from}->{item.unit_to} is not positive")
            key = (item.unit_from, item.unit_to)
            if key in self._factors and self._factors[key].factor != item.factor:
                raise UnitError(f"two factors for {item.unit_from}->{item.unit_to}")
            self._factors[key] = item
        self._temperatures = {
            f"{row['from']}->{row['to']}": dict(row) for row in temperature_formulas
        }
        self.sources = dict(sources or {})

    @property
    def units(self) -> tuple[str, ...]:
        """Every unit named on either side of a factor or a formula."""
        names: set[str] = set()
        for unit_from, unit_to in self._factors:
            names.update((unit_from, unit_to))
        for key in self._temperatures:
            left, right = key.split("->")
            names.update((left, right))
        return tuple(sorted(names))

    def conversion(self, unit_from: str, unit_to: str) -> Conversion:
        """The factor row for a pair, using the inverse when only one side is listed."""
        if unit_from == unit_to:
            return Conversion(
                unit_from=unit_from,
                unit_to=unit_to,
                factor=Decimal(1),
                quantity="identity",
                citation="same unit",
                source_id="",
            )
        direct = self._factors.get((unit_from, unit_to))
        if direct is not None:
            return direct
        inverse = self._factors.get((unit_to, unit_from))
        if inverse is not None:
            return Conversion(
                unit_from=unit_from,
                unit_to=unit_to,
                factor=Decimal(1) / inverse.factor,
                quantity=inverse.quantity,
                citation=f"inverse of {inverse.citation}",
                source_id=inverse.source_id,
                line_text=inverse.line_text,
            )
        path = self._path(unit_from, unit_to)
        if path is not None:
            factor = Decimal(1)
            citations = []
            source_id = ""
            for step_from, step_to in pairwise(path):
                row = self._factors.get((step_from, step_to))
                if row is not None:
                    factor *= row.factor
                    citations.append(row.citation)
                    source_id = row.source_id
                else:
                    inverse_row = self._factors[(step_to, step_from)]
                    factor *= Decimal(1) / inverse_row.factor
                    citations.append(f"inverse of {inverse_row.citation}")
                    source_id = inverse_row.source_id
            quantity = self._factors.get((path[0], path[1]))
            return Conversion(
                unit_from=unit_from,
                unit_to=unit_to,
                factor=factor,
                quantity=quantity.quantity if quantity else "",
                citation=" via ".join(citations),
                source_id=source_id,
                line_text="",
            )
        raise UnitError(f"no factor for {unit_from}->{unit_to}; {_MISSING}")

    def _path(self, unit_from: str, unit_to: str, *, max_hops: int = 3) -> list[str] | None:
        """Shortest chain of listed factors between two units, or None.

        A chain is only used when the table itself lists every step, so a
        compound factor is still traceable to printed lines.
        """
        neighbours: dict[str, set[str]] = {}
        for left, right in self._factors:
            neighbours.setdefault(left, set()).add(right)
            neighbours.setdefault(right, set()).add(left)
        frontier: list[list[str]] = [[unit_from]]
        for _ in range(max_hops):
            next_frontier: list[list[str]] = []
            for path in frontier:
                for step in sorted(neighbours.get(path[-1], ())):
                    if step in path:
                        continue
                    new_path = [*path, step]
                    if step == unit_to:
                        return new_path
                    next_frontier.append(new_path)
            frontier = next_frontier
        return None

    def convert(
        self, value: str | Decimal, unit_from: str, unit_to: str, *, places: int | None = None
    ) -> Decimal:
        """Convert ``value`` between two units, optionally rounding the result."""
        amount = _decimal(value)
        key = f"{unit_from}->{unit_to}"
        if key in self._temperatures or f"{unit_to}->{unit_from}" in self._temperatures:
            return _convert_temperature(amount, unit_from, unit_to)
        result = amount * self.conversion(unit_from, unit_to).factor
        return result if places is None else _round(result, places)

    def to_dict(self) -> dict[str, Any]:
        """Canonical, JSON-safe form of the whole table."""
        return {
            "units": list(self.units),
            "conversions": [item.to_dict() for item in self._factors.values()],
            "temperature_formulas": list(self._temperatures.values()),
            "sources": {key: dict(value) for key, value in self.sources.items()},
        }


def _decimal(value: object) -> Decimal:
    if isinstance(value, Decimal):
        return value
    if isinstance(value, float):
        raise UnitError("a float value is refused; pass a str or Decimal")
    try:
        return Decimal(str(value))
    except Exception as exc:
        raise UnitError(f"{value!r} is not a number") from exc


def _round(value: Decimal, places: int) -> Decimal:
    return value.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)


def _convert_temperature(value: Decimal, unit_from: str, unit_to: str) -> Decimal:
    kelvin = _to_kelvin(value, unit_from)
    if kelvin < ABSOLUTE_ZERO_K:
        raise UnitError(f"{value} {unit_from} is below absolute zero")
    if unit_to == "kelvin":
        return kelvin
    if unit_to == "degree_celsius":
        return kelvin - Decimal("273.15")
    if unit_to == "degree_fahrenheit":
        return kelvin * Decimal("1.8") - Decimal("459.67")
    raise UnitError(f"no temperature conversion to {unit_to}")


def _to_kelvin(value: Decimal, unit_from: str) -> Decimal:
    if unit_from == "kelvin":
        return value
    if unit_from == "degree_celsius":
        return value + Decimal("273.15")
    if unit_from == "degree_fahrenheit":
        return (value + Decimal("459.67")) / Decimal("1.8")
    raise UnitError(f"no temperature conversion from {unit_from}")


def load_table(path: str | Path) -> UnitTable:
    """Read the unit table and refuse a table that cannot name its source."""
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    sources = {str(source["id"]): source for source in raw.get("sources") or ()}
    if not sources:
        raise UnitError("the unit table carries no sources")
    for source in sources.values():
        if len(str(source.get("document_sha256", ""))) != SHA256_HEX_LENGTH:
            raise UnitError(f"source {source.get('id')} has no document hash")
    conversions = []
    for row in raw.get("conversions") or ():
        if str(row.get("source_id")) not in sources:
            raise UnitError(
                f"conversion {row.get('from')}->{row.get('to')} cites an unknown source"
            )
        conversions.append(
            Conversion(
                unit_from=str(row["from"]),
                unit_to=str(row["to"]),
                factor=Decimal(str(row["factor"])),
                quantity=str(row.get("quantity", "")),
                citation=str(row.get("citation", "")),
                source_id=str(row["source_id"]),
                line_text=str(row.get("line_text", "")),
            )
        )
    return UnitTable(
        conversions, temperature_formulas=raw.get("temperature_formulas") or (), sources=sources
    )
