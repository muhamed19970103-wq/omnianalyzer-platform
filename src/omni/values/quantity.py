"""Physical quantities with units, dimensions and exact conversions.

A dimension is a vector of integer exponents over the seven SI base dimensions
(length, mass, time, current, temperature, amount, luminous intensity). Two
quantities can be added only when their vectors match, and multiplication adds
the vectors - which is what stops ``kg + m`` from silently working.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Final

from omni.core.exceptions import OmniValueError

Dim = tuple[int, int, int, int, int, int, int]
DIMENSIONLESS: Final[Dim] = (0, 0, 0, 0, 0, 0, 0)
LENGTH: Final[Dim] = (1, 0, 0, 0, 0, 0, 0)
MASS: Final[Dim] = (0, 1, 0, 0, 0, 0, 0)
TIME: Final[Dim] = (0, 0, 1, 0, 0, 0, 0)
TEMPERATURE: Final[Dim] = (0, 0, 0, 0, 1, 0, 0)
VOLUME: Final[Dim] = (3, 0, 0, 0, 0, 0, 0)
AREA: Final[Dim] = (2, 0, 0, 0, 0, 0, 0)


class UnknownUnitError(OmniValueError):
    """Raised when a unit symbol is not registered."""


def _dim_name(dim: Dim) -> str:
    names = ("length", "mass", "time", "current", "temperature", "amount", "luminous")
    parts = [f"{name}^{power}" for name, power in zip(names, dim, strict=True) if power]
    return " ".join(parts) if parts else "dimensionless"


@dataclass(frozen=True, slots=True)
class Unit:
    """A unit of measure.

    ``factor`` converts to the SI base unit by multiplication; ``offset`` is added
    before scaling, which is what makes °C and °F affine rather than linear.
    """

    symbol: str
    dim: Dim
    factor: Decimal
    offset: Decimal = Decimal(0)
    name_en: str = ""
    name_ar: str = ""

    def __post_init__(self) -> None:
        if self.factor <= 0:
            raise OmniValueError(
                f"unit {self.symbol!r} must have a positive factor",
                code="OMNI-VAL-020",
                context={"symbol": self.symbol, "factor": str(self.factor)},
            )


def _unit(  # noqa: PLR0917 - a unit literal reads better positionally
    symbol: str,
    dim: Dim,
    factor: str,
    offset: str = "0",
    ar: str = "",
    en: str = "",
) -> Unit:
    return Unit(
        symbol=symbol,
        dim=dim,
        factor=Decimal(factor),
        offset=Decimal(offset),
        name_ar=ar,
        name_en=en,
    )


UNITS: Final[dict[str, Unit]] = {
    unit.symbol: unit
    for unit in (
        _unit("m", LENGTH, "1", ar="متر", en="metre"),
        _unit("cm", LENGTH, "0.01", ar="سنتيمتر", en="centimetre"),
        _unit("mm", LENGTH, "0.001", ar="مليمتر", en="millimetre"),
        _unit("km", LENGTH, "1000", ar="كيلومتر", en="kilometre"),
        _unit("in", LENGTH, "0.0254", ar="بوصة", en="inch"),
        _unit("ft", LENGTH, "0.3048", ar="قدم", en="foot"),
        _unit("kg", MASS, "1", ar="كيلوجرام", en="kilogram"),
        _unit("g", MASS, "0.001", ar="جرام", en="gram"),
        _unit("t", MASS, "1000", ar="طن", en="tonne"),
        _unit("lb", MASS, "0.45359237", ar="رطل", en="pound"),
        _unit("s", TIME, "1", ar="ثانية", en="second"),
        _unit("min", TIME, "60", ar="دقيقة", en="minute"),
        _unit("h", TIME, "3600", ar="ساعة", en="hour"),
        _unit("day", TIME, "86400", ar="يوم", en="day"),
        _unit("m2", AREA, "1", ar="متر مربع", en="square metre"),
        _unit("m3", VOLUME, "1", ar="متر مكعب", en="cubic metre"),
        _unit("L", VOLUME, "0.001", ar="لتر", en="litre"),
        _unit("mL", VOLUME, "0.000001", ar="ملليلتر", en="millilitre"),
        _unit("K", TEMPERATURE, "1", ar="كلفن", en="kelvin"),
        _unit("degC", TEMPERATURE, "1", "273.15", ar="درجة مئوية", en="degree Celsius"),
        _unit(
            "degF",
            TEMPERATURE,
            "0.5555555555555555555555555556",
            "255.3722222222222222222222222",
            ar="درجة فهرنهايت",
            en="degree Fahrenheit",
        ),
        _unit("pct", DIMENSIONLESS, "0.01", ar="نسبة مئوية", en="percent"),
        _unit("1", DIMENSIONLESS, "1", ar="بلا وحدة", en="one"),
    )
}


def get_unit(symbol: str) -> Unit:
    """Return a registered unit or raise :class:`UnknownUnitError`."""
    try:
        return UNITS[symbol]
    except KeyError as exc:
        raise UnknownUnitError(
            f"unknown unit {symbol!r}; register it in omni.values.quantity.UNITS",
            code="OMNI-VAL-021",
            context={"symbol": symbol, "known": sorted(UNITS)},
        ) from exc


@dataclass(frozen=True, slots=True)
class Quantity:
    """An exact amount with a unit."""

    value: Decimal
    unit: Unit

    def __post_init__(self) -> None:
        if not isinstance(self.value, Decimal):
            raise OmniValueError(
                "Quantity.value must be a Decimal",
                code="OMNI-VAL-022",
                context={"type": type(self.value).__name__},
            )

    @classmethod
    def parse(cls, text: str, unit_symbol: str) -> Quantity:
        """Parse a decimal string with a unit symbol."""
        return cls(Decimal(text.strip()), get_unit(unit_symbol))

    @property
    def dimension(self) -> Dim:
        """The dimension vector of this quantity."""
        return self.unit.dim

    def to_base(self) -> Decimal:
        """Return the value in SI base units."""
        return self.value * self.unit.factor + self.unit.offset

    def convert(self, target: str | Unit) -> Quantity:
        """Convert to another unit of the same dimension."""
        unit = get_unit(target) if isinstance(target, str) else target
        if unit.dim != self.unit.dim:
            raise OmniValueError(
                f"cannot convert {_dim_name(self.unit.dim)} to {_dim_name(unit.dim)}",
                code="OMNI-VAL-023",
                context={"from": self.unit.symbol, "to": unit.symbol},
            )
        base = self.to_base()
        return Quantity((base - unit.offset) / unit.factor, unit)

    def _require_same_dimension(self, other: Quantity) -> None:
        if self.unit.dim != other.unit.dim:
            raise OmniValueError(
                f"cannot combine {_dim_name(self.unit.dim)} with {_dim_name(other.unit.dim)}",
                code="OMNI-VAL-024",
                context={"left": self.unit.symbol, "right": other.unit.symbol},
            )

    def __add__(self, other: Quantity) -> Quantity:
        self._require_same_dimension(other)
        converted = other.convert(self.unit)
        return Quantity(self.value + converted.value, self.unit)

    def __sub__(self, other: Quantity) -> Quantity:
        self._require_same_dimension(other)
        converted = other.convert(self.unit)
        return Quantity(self.value - converted.value, self.unit)

    def __mul__(self, factor: Decimal | int) -> Quantity:
        return Quantity(self.value * Decimal(factor), self.unit)

    def __truediv__(self, divisor: Decimal | int) -> Quantity:
        if Decimal(divisor) == 0:
            raise OmniValueError(
                "division by zero", code="OMNI-VAL-009", context={"unit": self.unit.symbol}
            )
        return Quantity(self.value / Decimal(divisor), self.unit)

    def __eq__(self, other: object) -> bool:
        """Equality compares physical amounts, so 2 kg equals 2000 g."""
        if not isinstance(other, Quantity):
            return NotImplemented
        if self.unit.dim != other.unit.dim:
            return False
        return self.to_base() == other.to_base()

    def __hash__(self) -> int:
        """Hash of the base-unit amount, consistent with :meth:`__eq__`."""
        return hash((self.unit.dim, self.to_base()))

    def __str__(self) -> str:
        return f"{self.value} {self.unit.symbol}"


class Dimension:
    """Namespace for the dimension helpers used by callers and tests."""

    @staticmethod
    def name(dim: Dim) -> str:
        """Human readable dimension name, e.g. ``length^1 time^-1``."""
        return _dim_name(dim)

    @staticmethod
    def combine(left: Dim, right: Dim, sign: int = 1) -> Dim:
        """Add (``sign=1``) or subtract (``sign=-1``) two dimension vectors."""
        return tuple(a + sign * b for a, b in zip(left, right, strict=True))  # type: ignore[return-value]
