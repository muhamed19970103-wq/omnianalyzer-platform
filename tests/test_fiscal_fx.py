"""Unit-conversion tests for the dated rate table."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from omni.fiscal.fx import FxError, Rate, RateTable, convert

DAY = date(2026, 1, 15)


def _table() -> RateTable:
    return RateTable(
        [
            Rate(DAY, "USD", "EGP", Decimal("48.50"), source="central bank, 2026-01-15"),
            Rate(DAY, "EUR", "EGP", Decimal("52.75"), source="central bank, 2026-01-15"),
        ],
        base_currency="EGP",
    )


class TestConversion:
    """Known answers, and the rate used comes back with the result."""

    def test_usd_to_egp(self) -> None:
        """1,000 USD at 48.50 is 48,500.00 EGP."""
        payload = convert("1000.00", table=_table(), day=DAY, source="USD", target="EGP")
        assert payload["converted"] == "48500.00"
        assert payload["route"] == "direct"

    def test_inverse_is_used_and_named(self) -> None:
        """EGP to USD uses the inverse and says so."""
        payload = convert("4850.00", table=_table(), day=DAY, source="EGP", target="USD")
        assert payload["converted"] == "100.00"
        assert payload["route"] == "inverse"

    def test_triangulation_through_base(self) -> None:
        """USD to EUR goes through EGP: 100 USD is 4,850 EGP, which is 91.94 EUR."""
        payload = convert("100.00", table=_table(), day=DAY, source="USD", target="EUR")
        assert payload["route"] == "via:EGP"
        assert payload["converted"] == "91.94"

    def test_same_currency_is_identity(self) -> None:
        """Converting a currency to itself changes nothing."""
        payload = convert("12.34", table=_table(), day=DAY, source="EGP", target="EGP")
        assert payload["converted"] == "12.34"
        assert payload["route"] == "same"

    def test_missing_day_is_refused(self) -> None:
        """A day with no rate has no answer; nothing is interpolated."""
        with pytest.raises(FxError, match="no rate"):
            convert("100.00", table=_table(), day=date(2026, 1, 16), source="USD", target="EGP")

    def test_rounding_law_is_applied(self) -> None:
        """A conversion to zero places rounds under the declared law."""
        payload = convert(
            "0.10", table=_table(), day=DAY, source="USD", target="EGP", places=0, law="half_up"
        )
        assert payload["converted"] == "5"


class TestTable:
    """The table refuses what it cannot stand behind."""

    def test_two_rates_same_day_are_refused(self) -> None:
        """Two different rates for one pair and day is a defect."""
        with pytest.raises(FxError, match="two rates"):
            RateTable(
                [
                    Rate(DAY, "USD", "EGP", Decimal("48.50")),
                    Rate(DAY, "USD", "EGP", Decimal("48.60")),
                ]
            )

    def test_zero_rate_is_refused(self) -> None:
        """A rate of zero would erase the amount."""
        with pytest.raises(FxError, match="not positive"):
            RateTable([Rate(DAY, "USD", "EGP", Decimal("0"))])

    def test_float_amount_is_refused(self) -> None:
        """A float amount is refused, as everywhere in this package."""
        with pytest.raises(Exception, match="float"):
            convert(100.0, table=_table(), day=DAY, source="USD", target="EGP")
