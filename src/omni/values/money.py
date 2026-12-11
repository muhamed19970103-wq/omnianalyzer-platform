"""Decimal money with an explicit currency and an explicit rounding rule.

Three rules make this module safe to use in accounting software:

1. The amount is a :class:`~decimal.Decimal`, never a float. A binary float cannot
   represent 0.10, and a one-piastre difference is a defect.
2. Arithmetic between different currencies raises instead of guessing. Conversion
   is a separate, explicit call that takes the rate.
3. Rounding is never implicit: every operation that changes scale names its
   rounding mode, and the mode maps to a documented IEEE-754 / ISO rule.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import (
    ROUND_CEILING,
    ROUND_DOWN,
    ROUND_FLOOR,
    ROUND_HALF_DOWN,
    ROUND_HALF_EVEN,
    ROUND_HALF_UP,
    ROUND_UP,
    Decimal,
    InvalidOperation,
)
from enum import StrEnum
from typing import Final

from omni.core.exceptions import OmniValueError
from omni.format.numbers import number_text, numerals, set_numerals
from omni.values.text import DigitSystem

MAX_MINOR_UNITS: Final[int] = 6


class RoundingMode(StrEnum):
    """Rounding rules, mapped one-to-one onto :mod:`decimal` constants."""

    HALF_UP = "half_up"
    HALF_DOWN = "half_down"
    HALF_EVEN = "half_even"
    UP = "up"
    DOWN = "down"
    CEILING = "ceiling"
    FLOOR = "floor"

    def to_decimal(self) -> str:
        """Return the :mod:`decimal` rounding constant for this mode."""
        return {
            RoundingMode.HALF_UP: ROUND_HALF_UP,
            RoundingMode.HALF_DOWN: ROUND_HALF_DOWN,
            RoundingMode.HALF_EVEN: ROUND_HALF_EVEN,
            RoundingMode.UP: ROUND_UP,
            RoundingMode.DOWN: ROUND_DOWN,
            RoundingMode.CEILING: ROUND_CEILING,
            RoundingMode.FLOOR: ROUND_FLOOR,
        }[self]


@dataclass(frozen=True, slots=True)
class Currency:
    """An ISO-4217 style currency definition.

    ``minor_units`` is the number of decimal places the currency is legally
    divided into (EGP 2, JPY 0, KWD 3). It is data, not a constant of the code,
    because a jurisdiction may define a different display precision.
    """

    code: str
    minor_units: int
    name_en: str
    name_ar: str

    def __post_init__(self) -> None:
        if len(self.code) != 3 or not self.code.isalpha() or not self.code.isupper():
            raise OmniValueError(
                f"currency code must be three upper-case letters, got {self.code!r}",
                code="OMNI-VAL-001",
                context={"code": self.code},
            )
        if not 0 <= self.minor_units <= MAX_MINOR_UNITS:
            raise OmniValueError(
                f"minor_units must be between 0 and {MAX_MINOR_UNITS}",
                code="OMNI-VAL-002",
                context={"code": self.code, "minor_units": self.minor_units},
            )

    @property
    def quantum(self) -> Decimal:
        """The smallest representable amount, e.g. ``Decimal('0.01')``."""
        return Decimal(1).scaleb(-self.minor_units)


EGP = Currency("EGP", 2, "Egyptian Pound", "جنيه مصري")
USD = Currency("USD", 2, "US Dollar", "دولار أمريكي")
EUR = Currency("EUR", 2, "Euro", "يورو")
SAR = Currency("SAR", 2, "Saudi Riyal", "ريال سعودي")
AED = Currency("AED", 2, "UAE Dirham", "درهم إماراتي")
JPY = Currency("JPY", 0, "Japanese Yen", "ين ياباني")
KWD = Currency("KWD", 3, "Kuwaiti Dinar", "دينار كويتي")
# The rest of the region. A currency that is not registered is refused outright
# (OMNI-VAL-003), so a Bahraini or Omani amount could not be held at all, and the
# three-minor-unit currencies must not be given two places: rounding 1.234 BHD to
# 1.23 loses money the same way a wrong number does.
BHD = Currency("BHD", 3, "Bahraini Dinar", "دينار بحريني")
OMR = Currency("OMR", 3, "Omani Rial", "ريال عماني")
JOD = Currency("JOD", 3, "Jordanian Dinar", "دينار أردني")
TND = Currency("TND", 3, "Tunisian Dinar", "دينار تونسي")
LYD = Currency("LYD", 3, "Libyan Dinar", "دينار ليبي")
IQD = Currency("IQD", 3, "Iraqi Dinar", "دينار عراقي")
QAR = Currency("QAR", 2, "Qatari Riyal", "ريال قطري")
MAD = Currency("MAD", 2, "Moroccan Dirham", "درهم مغربي")
DZD = Currency("DZD", 2, "Algerian Dinar", "دينار جزائري")
YER = Currency("YER", 2, "Yemeni Rial", "ريال يمني")
SYP = Currency("SYP", 2, "Syrian Pound", "ليرة سورية")
LBP = Currency("LBP", 2, "Lebanese Pound", "ليرة لبنانية")
SDG = Currency("SDG", 2, "Sudanese Pound", "جنيه سوداني")

CURRENCIES: Final[dict[str, Currency]] = {
    currency.code: currency
    for currency in (
        EGP,
        USD,
        EUR,
        SAR,
        AED,
        JPY,
        KWD,
        BHD,
        OMR,
        JOD,
        TND,
        LYD,
        IQD,
        QAR,
        MAD,
        DZD,
        YER,
        SYP,
        LBP,
        SDG,
    )
}


def get_currency(code: str) -> Currency:
    """Return a known currency by ISO code, or raise a typed error."""
    try:
        return CURRENCIES[code.upper()]
    except KeyError as exc:
        raise OmniValueError(
            f"unknown currency {code!r}; register it before use",
            code="OMNI-VAL-003",
            context={"code": code, "known": sorted(CURRENCIES)},
        ) from exc


@dataclass(frozen=True, slots=True)
class Money:
    """An exact amount in one currency."""

    amount: Decimal
    currency: Currency

    def __post_init__(self) -> None:
        if not isinstance(self.amount, Decimal):
            raise OmniValueError(
                "Money.amount must be a Decimal; a float amount is a silent rounding bug",
                code="OMNI-VAL-004",
                context={"type": type(self.amount).__name__},
            )
        if not self.amount.is_finite():
            raise OmniValueError(
                "Money.amount must be finite",
                code="OMNI-VAL-005",
                context={"amount": str(self.amount)},
            )

    # ---- construction -------------------------------------------------
    @classmethod
    def zero(cls, currency: Currency) -> Money:
        """Return a zero amount in ``currency``."""
        return cls(Decimal(0), currency)

    @classmethod
    def parse(cls, text: str, currency: Currency) -> Money:
        """Parse a decimal string, rejecting anything that is not exact."""
        try:
            amount = Decimal(text.strip())
        except InvalidOperation as exc:
            raise OmniValueError(
                f"cannot parse {text!r} as a decimal amount",
                code="OMNI-VAL-006",
                context={"text": text, "currency": currency.code},
            ) from exc
        return cls(amount, currency)

    # ---- guards -------------------------------------------------------
    def _require_same_currency(self, other: Money) -> None:
        if self.currency != other.currency:
            raise OmniValueError(
                f"cannot combine {self.currency.code} with {other.currency.code}; "
                "convert explicitly with an exchange rate",
                code="OMNI-VAL-007",
                context={
                    "left": self.currency.code,
                    "right": other.currency.code,
                },
            )

    # ---- arithmetic ---------------------------------------------------
    def __add__(self, other: Money) -> Money:
        self._require_same_currency(other)
        return Money(self.amount + other.amount, self.currency)

    def __sub__(self, other: Money) -> Money:
        self._require_same_currency(other)
        return Money(self.amount - other.amount, self.currency)

    def __neg__(self) -> Money:
        return Money(-self.amount, self.currency)

    def __abs__(self) -> Money:
        return Money(abs(self.amount), self.currency)

    def __mul__(self, factor: Decimal | int) -> Money:
        if isinstance(factor, float):
            raise OmniValueError(
                "refusing to multiply money by a float; use Decimal",
                code="OMNI-VAL-008",
                context={"factor": repr(factor)},
            )
        return Money(self.amount * Decimal(factor), self.currency)

    def __truediv__(self, divisor: Decimal | int) -> Money:
        if isinstance(divisor, float):
            raise OmniValueError(
                "refusing to divide money by a float; use Decimal",
                code="OMNI-VAL-008",
                context={"divisor": repr(divisor)},
            )
        if Decimal(divisor) == 0:
            raise OmniValueError(
                "division by zero", code="OMNI-VAL-009", context={"currency": self.currency.code}
            )
        return Money(self.amount / Decimal(divisor), self.currency)

    def ratio(self, other: Money) -> Decimal:
        """Return ``self / other`` as a plain Decimal (a dimensionless ratio)."""
        self._require_same_currency(other)
        if other.amount == 0:
            raise OmniValueError(
                "ratio with a zero denominator",
                code="OMNI-VAL-009",
                context={"currency": self.currency.code},
            )
        return self.amount / other.amount

    # ---- rounding -----------------------------------------------------
    def quantize(
        self,
        mode: RoundingMode = RoundingMode.HALF_UP,
        minor_units: int | None = None,
    ) -> Money:
        """Round to the currency's scale (or ``minor_units``) using ``mode``."""
        places = self.currency.minor_units if minor_units is None else minor_units
        quantum = Decimal(1).scaleb(-places)
        return Money(self.amount.quantize(quantum, rounding=mode.to_decimal()), self.currency)

    def allocate(self, weights: list[Decimal]) -> list[Money]:
        """Split the amount by ``weights`` without losing or inventing a piastre.

        Uses the largest-remainder method: every part is floored to the currency
        quantum, then the remaining units go to the largest fractional remainders
        (ties broken by index) so that the parts sum exactly to the original.
        """
        if not weights:
            raise OmniValueError(
                "allocate requires at least one weight",
                code="OMNI-VAL-010",
                context={"currency": self.currency.code},
            )
        if any(weight < 0 for weight in weights):
            raise OmniValueError(
                "weights must be non-negative",
                code="OMNI-VAL-011",
                context={"weights": [str(weight) for weight in weights]},
            )
        total_weight = sum(weights, Decimal(0))
        if total_weight == 0:
            raise OmniValueError(
                "weights must not sum to zero",
                code="OMNI-VAL-012",
                context={"currency": self.currency.code},
            )
        quantum = self.currency.quantum
        if self.amount < 0:
            # Split the magnitude and put the sign back on every part. Splitting a
            # negative amount floors away from zero, the remainder goes negative
            # and the loop below hands out nothing: -100 over three weights came
            # back as -33.33 each, a piastre short of -100.
            parts = Money(-self.amount, self.currency).allocate(weights)
            return [Money(-part.amount, self.currency) for part in parts]
        exact = [self.amount * weight / total_weight for weight in weights]
        floored = [amount.quantize(quantum, rounding=ROUND_DOWN) for amount in exact]
        remainder_units = int((self.amount - sum(floored, Decimal(0))) / quantum)
        order = sorted(
            range(len(weights)),
            key=lambda index: (-(exact[index] - floored[index]), index),
        )
        parts = list(floored)
        for index in order[: max(0, remainder_units)]:
            parts[index] += quantum
        return [Money(part, self.currency) for part in parts]

    def to_minor_units(self) -> int:
        """Return the amount as an integer number of minor units."""
        scaled = self.amount.scaleb(self.currency.minor_units)
        if scaled != scaled.to_integral_value():
            raise OmniValueError(
                f"amount {self.amount} is not a whole number of minor units "
                f"for {self.currency.code}",
                code="OMNI-VAL-013",
                context={"amount": str(self.amount), "currency": self.currency.code},
            )
        return int(scaled)

    def convert(
        self,
        rate: Decimal,
        target: Currency,
        mode: RoundingMode = RoundingMode.HALF_UP,
    ) -> Money:
        """Convert at an explicit rate and round to the target currency scale."""
        if rate <= 0:
            raise OmniValueError(
                "exchange rate must be positive",
                code="OMNI-VAL-014",
                context={"rate": str(rate), "target": target.code},
            )
        converted = Money(self.amount * rate, target)
        return converted.quantize(mode)

    # ---- comparison / rendering ---------------------------------------
    def __eq__(self, other: object) -> bool:
        if not isinstance(other, Money):
            return NotImplemented
        return self.currency == other.currency and self.amount == other.amount

    def __hash__(self) -> int:
        return hash((self.amount, self.currency.code))

    def __lt__(self, other: Money) -> bool:
        self._require_same_currency(other)
        return self.amount < other.amount

    def __le__(self, other: Money) -> bool:
        self._require_same_currency(other)
        return self.amount <= other.amount

    def __gt__(self, other: Money) -> bool:
        self._require_same_currency(other)
        return self.amount > other.amount

    def __ge__(self, other: Money) -> bool:
        self._require_same_currency(other)
        return self.amount >= other.amount

    def __str__(self) -> str:
        rounded = self.quantize()
        return f"{rounded.amount} {self.currency.code}"

    def format(self, *, digits: DigitSystem | None = None) -> str:
        """Render with grouped thousands, in the program's numeral system.

        الشكل من `omni.format.numbers`؛ `digits` فاضل عشان المستدعي القديم.
        """
        rounded = self.quantize()
        previous = numerals()
        if digits is not None:
            set_numerals("latin" if digits is DigitSystem.LATIN else "arabic")
        try:
            text = number_text(rounded.amount, "money", places=self.currency.minor_units)
        finally:
            set_numerals(previous)
        return f"{text} {self.currency.code}"
