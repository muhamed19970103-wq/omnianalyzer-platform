"""Money: an exact Decimal, a declared currency, the currency's legal scale."""

from __future__ import annotations

from decimal import Decimal

from omni.normalization.money import MoneyPolicy, read_money
from omni.values.money import RoundingMode


class TestTheCurrency:
    """The currency comes from the text or the policy, and an assumed one is recorded."""

    def test_the_currency_in_the_text_wins(self) -> None:
        """An amount that names its currency is read in that currency."""
        reading = read_money("1,234.56 ج.م")
        assert reading.currency is not None
        assert reading.currency.code == "EGP"
        assert reading.amount is not None
        assert reading.amount.amount == Decimal("1234.56")

    def test_the_policy_default_applies_when_the_text_is_silent(self) -> None:
        """A column with no currency uses the project's declared currency."""
        reading = read_money("1,234.56", policy=MoneyPolicy(default_currency="EGP"))
        assert reading.currency is not None
        assert reading.currency.code == "EGP"

    def test_a_currency_argument_overrides_the_text(self) -> None:
        """The column's declaration is the stronger statement."""
        reading = read_money("100", currency="USD", policy=MoneyPolicy(default_currency="EGP"))
        assert reading.currency is not None
        assert reading.currency.code == "USD"

    def test_an_unknown_currency_is_refused(self) -> None:
        """ABC is three letters and no currency."""
        reading = read_money("100", currency="ABC")
        assert not reading.ok
        assert reading.code == "OMNI-NRM-011"
        assert "ISO 4217" in reading.reason_ar

    def test_no_currency_and_no_default_is_refused(self) -> None:
        """An amount with no currency cannot enter a total."""
        reading = read_money("100", policy=MoneyPolicy(default_currency=None))
        assert reading.code == "OMNI-NRM-012"


class TestTheScale:
    """Rounding to the currency's ISO 4217 minor units, with the mode recorded in the trace."""

    def test_two_decimal_currency_rounds_half_up(self) -> None:
        """The project default: a half goes up."""
        reading = read_money("1,234.565", currency="EGP")
        assert reading.amount is not None
        assert reading.amount.amount == Decimal("1234.57")

    def test_three_decimal_currency_keeps_three_places(self) -> None:
        """The Kuwaiti dinar has three places and a two-place reading is a loss."""
        reading = read_money("1.2345", currency="KWD")
        assert reading.currency is not None
        assert reading.currency.minor_units == 3
        assert reading.amount is not None
        assert reading.amount.amount == Decimal("1.235")

    def test_zero_decimal_currency_has_no_places(self) -> None:
        """The yen has no minor unit, so 1234.4 is 1234."""
        reading = read_money("1234.4", currency="JPY")
        assert reading.currency is not None
        assert reading.currency.minor_units == 0
        assert reading.amount is not None
        assert reading.amount.amount == Decimal("1234")

    def test_the_rounding_mode_is_the_policys(self) -> None:
        """Half-even is a jurisdiction's choice, and the policy carries it."""
        reading = read_money(
            "1,234.565", currency="EGP", policy=MoneyPolicy(rounding=RoundingMode.HALF_EVEN)
        )
        assert reading.amount is not None
        assert reading.amount.amount == Decimal("1234.56")

    def test_a_currency_without_declared_precision_is_not_rounded(self) -> None:
        """A guess about the scale is how a three-decimal amount loses a piastre."""
        reading = read_money("1.2345", currency="PLN")
        assert reading.value == Decimal("1.2345")
        assert reading.amount is None
        assert reading.note_code == "OMNI-NRM-017"

    def test_a_three_decimal_currency_reads_the_dot_as_a_decimal_point(self) -> None:
        """1.234 KWD is one dinar and a bit, and the currency's scale is the reason."""
        reading = read_money("1.234", currency="KWD")
        assert reading.amount is not None
        assert reading.amount.amount == Decimal("1.234")


class TestTheTraceAndTheExplanation:
    """Every money reading carries its steps and the Arabic sentence a user can read."""

    def test_the_rounding_is_recorded_as_a_step(self) -> None:
        """A rounded amount is a changed value, and a change needs a trace."""
        reading = read_money("1,234.5678", currency="EGP")
        assert "N-NUM-06" in reading.trace.applied

    def test_an_unrounded_amount_has_no_rounding_step(self) -> None:
        """A value that was already at scale was not changed."""
        reading = read_money("1,234.56", currency="EGP")
        assert "N-NUM-06" not in reading.trace.applied

    def test_the_explanation_names_the_currency_in_arabic(self) -> None:
        """The user reads «جنيه مصري», not EGP."""
        text = read_money("1,234.56 ج.م").explain_ar()
        assert "جنيه مصري" in text
        assert "1234.56" in text

    def test_the_explanation_states_the_scale(self) -> None:
        """The sentence says why the amount has two places."""
        assert "ISO 4217" in read_money("100", currency="EGP").explain_ar()

    def test_a_refusal_explains_itself(self) -> None:
        """A refused amount still tells the user why."""
        assert read_money("100", currency="ABC").explain_ar()
