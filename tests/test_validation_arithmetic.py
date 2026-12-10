"""Invoice arithmetic: the sums that must close, and the piastre that matters."""

from __future__ import annotations

from decimal import Decimal

import pytest

from omni.validation.arithmetic import (
    LineItem,
    MoneyPathError,
    as_decimal,
    check_cross_foot,
    check_line_totals,
    check_lines_sum,
    check_net_plus_tax,
    check_no_floats,
    check_tax,
    validate_invoice_math,
)

ITEMS = [
    LineItem(1, Decimal("2"), Decimal("500.00"), Decimal("1000.00"), "صنف أ"),
    LineItem(2, Decimal("3"), Decimal("100.00"), Decimal("300.00"), "صنف ب"),
]


class TestTheLines:
    """Line total equals quantity times price, and the lines add up to the subtotal."""

    def test_a_balanced_invoice_passes(self) -> None:
        """Every check the document supports, and none of them complains."""
        result = validate_invoice_math(
            subtotal=Decimal("1300.00"),
            tax=Decimal("182.00"),
            tax_rate=Decimal("0.14"),
            total=Decimal("1482.00"),
            items=ITEMS,
        )
        assert result.ok
        assert result.findings == ()

    def test_a_line_total_mismatch_is_reported_with_both_sides(self) -> None:
        """The finding carries what was written and what the arithmetic says."""
        broken = [LineItem(1, Decimal("2"), Decimal("500.00"), Decimal("900.00"))]
        found = check_line_totals(broken)
        assert len(found) == 1
        assert found[0].code == "OMNI-VAL-031"
        assert found[0].evidence["written"] == "900.00"
        assert found[0].evidence["computed"] == "1000.00"

    def test_a_matching_line_is_silent(self) -> None:
        """A correct line produces no finding at all."""
        assert check_line_totals(ITEMS) == []

    def test_lines_that_do_not_sum_to_the_subtotal(self) -> None:
        """The subtotal is recomputed from the lines, never trusted."""
        found = check_lines_sum(ITEMS, Decimal("1300.05"))
        assert found[0].code == "OMNI-VAL-030"
        assert found[0].evidence["difference"] == "-0.05"

    def test_the_document_is_never_adjusted(self) -> None:
        """The check reports; it does not write a corrected subtotal anywhere."""
        item = LineItem(1, Decimal("2"), Decimal("500.00"), Decimal("900.00"))
        check_line_totals([item])
        assert item.line_total == Decimal("900.00")


class TestTheTax:
    """Tax equals base times rate, and net plus tax equals the gross the document states."""

    def test_tax_that_matches_the_base_times_the_rate(self) -> None:
        """14% of 1300 is 182."""
        assert check_tax(Decimal("1300"), Decimal("0.14"), Decimal("182.00")) == []

    def test_tax_that_does_not_match(self) -> None:
        """The finding names the base, the rate and the expected amount."""
        found = check_tax(Decimal("1300"), Decimal("0.14"), Decimal("180.00"))
        assert found[0].code == "OMNI-VAL-032"
        assert found[0].evidence["expected"] == "182.00"

    def test_a_rate_outside_zero_to_one_is_reported(self) -> None:
        """A rate written as 14 instead of 0.14 is a mistake, not a 1400% tax."""
        found = check_tax(Decimal("1300"), Decimal("14"), Decimal("182"))
        assert found[0].code == "OMNI-VAL-036"

    def test_net_plus_tax_must_equal_the_total(self) -> None:
        """The last sum a reader checks with a calculator."""
        assert check_net_plus_tax(Decimal("1300"), Decimal("182"), Decimal("1482")) == []
        found = check_net_plus_tax(Decimal("1300"), Decimal("182"), Decimal("1500"))
        assert found[0].code == "OMNI-VAL-033"


class TestTolerance:
    """A difference inside the tolerance is silent; outside it the finding carries it."""

    def test_one_piastre_is_absorbed(self) -> None:
        """A one-piastre difference is a rounding artefact of a two-decimal currency."""
        assert check_lines_sum(ITEMS, Decimal("1300.01")) == []

    def test_two_piastres_are_reported(self) -> None:
        """Two piastres is a difference, not an artefact."""
        assert check_lines_sum(ITEMS, Decimal("1300.02")) != []

    def test_a_three_decimal_currency_can_pass_its_own_tolerance(self) -> None:
        """The tolerance belongs to the currency, so the caller declares it."""
        items = [LineItem(1, Decimal("1"), Decimal("1.234"), Decimal("1.235"))]
        assert check_line_totals(items, tolerance=Decimal("0.001")) == []
        assert check_line_totals(items, tolerance=Decimal("0.0001")) != []


class TestTheMoneyPath:
    """A float on the money path is refused instead of being rounded into a wrong figure."""

    def test_a_float_is_refused(self) -> None:
        """A binary float in a money path is a defect, not a conversion."""
        with pytest.raises(MoneyPathError):
            as_decimal(0.1)

    def test_a_float_reaching_a_check_is_refused(self) -> None:
        """The refusal happens at the check, not somewhere inside the arithmetic."""
        with pytest.raises(MoneyPathError):
            check_tax(Decimal("100"), 0.14, Decimal("14"))  # type: ignore[arg-type]

    def test_a_float_in_a_row_is_reported_as_a_finding(self) -> None:
        """A float column is a finding the report can show, not a crash."""
        found = check_no_floats({"amount": 12.5, "tax": Decimal("1.75")})
        assert len(found) == 1
        assert found[0].code == "OMNI-VAL-035"

    def test_a_decimal_string_is_read_exactly(self) -> None:
        """Text from a cell becomes the Decimal it says, with no float in between."""
        assert as_decimal("0.1") + as_decimal("0.2") == Decimal("0.3")

    def test_a_bool_is_not_an_amount(self) -> None:
        """True is not one pound."""
        with pytest.raises(MoneyPathError):
            as_decimal(True)


class TestWhatIsNotChecked:
    """A missing figure is not a mismatch, and the check does not invent one."""

    def test_a_missing_tax_line_is_not_a_zero_tax_line(self) -> None:
        """An absent field is absent; inventing a zero would invent a finding."""
        result = validate_invoice_math(subtotal=Decimal("1300"), items=ITEMS)
        assert result.ok
        assert result.findings == ()

    def test_the_cross_foot_of_a_statement(self) -> None:
        """The column totals of a statement add to its grand total."""
        columns = {"assets": Decimal("100"), "liabilities": Decimal("40")}
        assert check_cross_foot(columns, Decimal("140")) == []
        found = check_cross_foot(columns, Decimal("150"))
        assert found[0].code == "OMNI-VAL-034"
        assert found[0].evidence["difference"] == "-10"
