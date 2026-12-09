"""Rounding, allocation and currency safety for Decimal money."""

from __future__ import annotations

from decimal import Decimal

import pytest

from omni.core.exceptions import OmniValueError
from omni.values.money import EGP, KWD, USD, Currency, Money, RoundingMode


@pytest.mark.parametrize(
    ("text", "mode", "expected"),
    [
        ("1.005", RoundingMode.HALF_UP, "1.01"),
        ("1.005", RoundingMode.HALF_DOWN, "1.00"),
        ("1.005", RoundingMode.HALF_EVEN, "1.00"),
        ("1.015", RoundingMode.HALF_EVEN, "1.02"),
        ("1.001", RoundingMode.UP, "1.01"),
        ("1.009", RoundingMode.DOWN, "1.00"),
        ("-1.001", RoundingMode.CEILING, "-1.00"),
        ("-1.001", RoundingMode.FLOOR, "-1.01"),
        ("-1.005", RoundingMode.HALF_UP, "-1.01"),
        ("2.5", RoundingMode.HALF_EVEN, "2.50"),
        ("0.005", RoundingMode.HALF_UP, "0.01"),
        ("0.004", RoundingMode.HALF_UP, "0.00"),
    ],
)
def test_rounding_modes_at_the_boundary(text: str, mode: RoundingMode, expected: str) -> None:
    assert str(Money.parse(text, EGP).quantize(mode).amount) == expected


def test_half_even_is_bankers_rounding() -> None:
    values = ["0.015", "0.025", "0.035", "0.045"]
    rounded = [str(Money.parse(v, EGP).quantize(RoundingMode.HALF_EVEN).amount) for v in values]
    assert rounded == ["0.02", "0.02", "0.04", "0.04"]


def test_zero_minor_unit_currency_rounds_to_whole_units() -> None:
    jpy_like = Currency("JPY", 0, "Japanese Yen", "ين ياباني")
    assert str(Money.parse("1234.5", jpy_like).quantize().amount) == "1235"


def test_three_minor_units_currency_keeps_three_places() -> None:
    assert str(Money.parse("1.2345", KWD).quantize().amount) == "1.235"


def test_allocation_sums_exactly() -> None:
    total = Money.parse("100.00", EGP)
    parts = total.allocate([Decimal(1), Decimal(1), Decimal(1)])
    assert [str(part.amount) for part in parts] == ["33.34", "33.33", "33.33"]
    assert sum((part.amount for part in parts), Decimal(0)) == Decimal("100.00")


def test_allocation_respects_weights() -> None:
    total = Money.parse("1000.00", EGP)
    parts = total.allocate([Decimal(3), Decimal(1)])
    assert [str(part.amount) for part in parts] == ["750.00", "250.00"]


def test_allocation_rejects_zero_weights() -> None:
    with pytest.raises(OmniValueError, match="sum to zero"):
        Money.parse("10.00", EGP).allocate([Decimal(0), Decimal(0)])


def test_currency_mismatch_is_refused() -> None:
    with pytest.raises(OmniValueError, match="convert explicitly"):
        _ = Money.parse("10.00", EGP) + Money.parse("10.00", USD)


def test_float_amount_is_refused() -> None:
    with pytest.raises(OmniValueError, match="must be a Decimal"):
        Money(10.5, EGP)  # type: ignore[arg-type]


def test_float_multiplication_is_refused() -> None:
    with pytest.raises(OmniValueError, match="float"):
        _ = Money.parse("10.00", EGP) * 1.5  # type: ignore[operator]


def test_minor_units_conversion() -> None:
    assert Money.parse("1240.05", EGP).to_minor_units() == 124005
    with pytest.raises(OmniValueError, match="whole number of minor units"):
        Money.parse("1240.005", EGP).to_minor_units()


def test_conversion_rounds_to_target_scale() -> None:
    converted = Money.parse("100.00", USD).convert(Decimal("50.1234"), EGP)
    assert converted.currency == EGP
    assert str(converted.amount) == "5012.34"


def test_negative_and_abs() -> None:
    value = Money.parse("-5.00", EGP)
    assert str((-value).amount) == "5.00"
    assert str(abs(value).amount) == "5.00"


def test_format_uses_currency_scale() -> None:
    assert Money.parse("1234567.891", EGP).format() == "1,234,567.89 EGP"
