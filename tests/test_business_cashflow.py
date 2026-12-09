"""Cash flow: section totals, the carried balance, coverage and scenarios."""

from __future__ import annotations

from decimal import Decimal
from typing import ClassVar

import pytest

from omni.business.cashflow import (
    CashFlowError,
    Flow,
    dscr,
    runway_months,
    scenario,
    summarise,
)


class TestSummarise:
    """Flows add by section and the balance carries forward."""

    FLOWS: ClassVar[list[Flow]] = [
        Flow("operating", "cash from sales", "500"),
        Flow("operating", "wages", "-200"),
        Flow("investing", "equipment", "-150"),
        Flow("financing", "loan repayment", "-100"),
    ]

    def test_section_totals(self) -> None:
        """Operating 300, investing -150, financing -100."""
        result = summarise(self.FLOWS, opening_balance="1000")
        assert result.sections["operating"] == Decimal("300.00")
        assert result.sections["investing"] == Decimal("-150.00")
        assert result.sections["financing"] == Decimal("-100.00")

    def test_closing_balance_is_opening_plus_net(self) -> None:
        """1000 opening plus 50 net is 1050."""
        result = summarise(self.FLOWS, opening_balance="1000")
        assert result.net_change == Decimal("50.00")
        assert result.closing_balance == Decimal("1050.00")

    def test_opening_balance_defaults_to_zero(self) -> None:
        """A caller that gives no balance starts at zero."""
        result = summarise([Flow("operating", "sales", "10")])
        assert result.closing_balance == Decimal("10.00")

    def test_unknown_section_is_refused(self) -> None:
        """A fourth section would break the total's meaning."""
        with pytest.raises(CashFlowError, match="section must be"):
            summarise([Flow("other", "sales", "10")])

    def test_amount_is_read_exactly(self) -> None:
        """A string amount becomes a Decimal once, in the flow itself."""
        flow = Flow("operating", "sales", "0.1")
        assert flow.amount == Decimal("0.1")

    def test_float_amount_is_refused(self) -> None:
        """A float is not exact, so it never enters a balance."""
        with pytest.raises(CashFlowError, match="float"):
            Flow("operating", "sales", 0.1)


class TestCoverage:
    """Coverage and runway refuse to invent a number."""

    def test_dscr(self) -> None:
        """(100 + 20 + 10) / (10 + 30) is 3.25."""
        assert dscr(net_profit="100", depreciation="20", interest="10", principal="30") == Decimal(
            "3.2500"
        )

    def test_dscr_without_service_is_refused(self) -> None:
        """No payment means no coverage ratio."""
        with pytest.raises(CashFlowError, match="coverage is undefined"):
            dscr(net_profit="100", depreciation="20", interest="0", principal="0")

    def test_runway(self) -> None:
        """300 of cash at a burn of 100 is 3 months."""
        assert runway_months(cash="300", monthly_burn="100") == Decimal("3.00")

    def test_runway_without_burn_is_none(self) -> None:
        """Cash that is not being consumed has no runway."""
        assert runway_months(cash="300", monthly_burn="0") is None
        assert runway_months(cash="300", monthly_burn="-50") is None


class TestScenario:
    """A case states its factors and applies them to the lines it names."""

    BASE: ClassVar[dict[str, str]] = {"sales": "100", "cost": "40", "rent": "10"}

    def test_factor_applies_to_the_named_line_only(self) -> None:
        """A 1.2 factor on sales leaves cost and rent alone."""
        case = scenario("best", self.BASE, {"sales": "1.2"})
        assert case.lines["sales"] == Decimal("120.00")
        assert case.lines["cost"] == Decimal("40.00")
        assert case.total == Decimal("170.00")

    def test_factors_are_kept_in_the_result(self) -> None:
        """A reader can see what the case assumed."""
        case = scenario("worst", self.BASE, {"sales": "0.8"})
        assert case.factors == {"sales": Decimal("0.8")}

    def test_unknown_line_is_refused(self) -> None:
        """A factor on a line that does not exist is a mistake, not a no-op."""
        with pytest.raises(CashFlowError, match="do not exist"):
            scenario("best", self.BASE, {"marketing": "1.5"})

    def test_empty_base_is_refused(self) -> None:
        """A scenario over nothing is nothing."""
        with pytest.raises(CashFlowError, match="at least one base line"):
            scenario("best", {}, {"sales": "1.1"})

    def test_to_dict_is_json_safe(self) -> None:
        """Every number leaves as a string."""
        payload = scenario("best", self.BASE, {"sales": "1.2"}).to_dict()
        assert payload["lines"]["sales"] == "120.00"
        assert payload["factors"] == {"sales": "1.2"}
