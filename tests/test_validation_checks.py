"""Field and row checks: required, pattern, allowed, range, order, unique, sum."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from omni.validation.checks import (
    FieldCheck,
    check_allowed,
    check_date_order,
    check_pattern,
    check_range,
    check_required,
    check_sum_equals,
    check_unique,
    validate_rows,
)

ROWS = [
    {"code": "A-1", "amount": Decimal("100"), "vat": Decimal("14"), "total": Decimal("114")},
    {"code": "A-2", "amount": Decimal("200"), "vat": Decimal("28"), "total": Decimal("228")},
]


class TestFieldChecks:
    """The declared field checks: required, pattern, allowed, range, date order, unique, sum."""

    def test_a_required_field_that_is_empty_is_named_with_its_row(self) -> None:
        """The user is told which row, not that something somewhere is missing."""
        rows = [{"code": "A-1"}, {"code": ""}]
        found = check_required(rows, "code")
        assert len(found) == 1
        assert found[0].code == "OMNI-VAL-050"
        assert found[0].evidence["row"] == "1"

    def test_zero_is_a_value_not_an_absence(self) -> None:
        """A zero amount is data; treating it as missing would lose a real row."""
        assert check_required([{"amount": Decimal("0")}], "amount") == []

    def test_a_pattern_mismatch_is_reported(self) -> None:
        """A code with the wrong shape is caught before it joins anything."""
        found = check_pattern([{"code": "A1"}, {"code": "A-2"}], "code", r"[A-Z]-\d")
        assert len(found) == 1
        assert found[0].code == "OMNI-VAL-053"

    def test_a_value_outside_the_allowed_list(self) -> None:
        """A status that is not one of the declared statuses."""
        rows = [{"status": "مفتوح"}, {"status": "مقفول؟"}]
        found = check_allowed(rows, "status", ["مفتوح", "مقفول"])
        assert len(found) == 1
        assert found[0].code == "OMNI-VAL-052"

    def test_a_number_outside_its_range(self) -> None:
        """A quantity of -5 is outside 0 to 1000."""
        found = check_range([{"qty": Decimal("-5")}], "qty", low=Decimal("0"), high=Decimal("1000"))
        assert len(found) == 1
        assert found[0].code == "OMNI-VAL-051"

    def test_a_date_outside_its_range(self) -> None:
        """A posting date in 1970 is outside the period."""
        rows = [{"posted": date(1970, 1, 1)}]
        found = check_range(rows, "posted", low=date(2020, 1, 1), high=date(2030, 1, 1))
        assert len(found) == 1

    def test_a_value_inside_its_range_is_silent(self) -> None:
        """The check only speaks when something is wrong."""
        found = check_range([{"qty": Decimal("5")}], "qty", low=Decimal("0"), high=Decimal("10"))
        assert found == []

    def test_a_start_date_after_its_end_date(self) -> None:
        """The finding carries both dates so the reviewer sees the inversion."""
        rows = [{"start": date(2026, 3, 1), "end": date(2026, 2, 1)}]
        found = check_date_order(rows, "start", "end")
        assert len(found) == 1
        assert found[0].code == "OMNI-VAL-055"

    def test_a_duplicate_key_names_every_row(self) -> None:
        """Both rows are named, because neither is the original."""
        rows = [{"code": "A"}, {"code": "B"}, {"code": "A"}]
        found = check_unique(rows, "code")
        assert len(found) == 1
        assert found[0].evidence["rows"] == "0, 2"

    def test_a_sum_that_does_not_equal_its_total(self) -> None:
        """The detail columns must add up to the total the row states."""
        rows = [{"amount": Decimal("100"), "vat": Decimal("14"), "total": Decimal("120")}]
        found = check_sum_equals(rows, ("amount", "vat"), "total")
        assert len(found) == 1
        assert found[0].code == "OMNI-VAL-056"

    def test_a_sum_that_equals_its_total_is_silent(self) -> None:
        """No finding when the row closes."""
        assert check_sum_equals(ROWS, ("amount", "vat"), "total") == []


class TestDeclaredChecks:
    """A declared set of checks runs over rows and names the row that failed."""

    def test_declared_checks_run_in_one_pass(self) -> None:
        """A table's rules are data, and one call returns one report."""
        rows = [{"code": "A-1", "amount": Decimal("100")}, {"code": "", "amount": Decimal("-1")}]
        result = validate_rows(
            rows,
            [
                FieldCheck("required", "code"),
                FieldCheck("range", "amount", {"low": Decimal("0")}),
            ],
            subject="invoices",
        )
        assert not result.ok
        assert result.by_code() == {"OMNI-VAL-050": 1, "OMNI-VAL-051": 1}

    def test_a_clean_table_produces_no_findings(self) -> None:
        """Nothing to report is a result, not a silence."""
        result = validate_rows(ROWS, [FieldCheck("required", "code")], subject="invoices")
        assert result.ok
        assert result.findings == ()

    def test_an_unknown_check_kind_is_refused(self) -> None:
        """A typo in a declared check must not pass as 'nothing to check'."""
        with pytest.raises(ValueError, match="unknown check kind"):
            validate_rows(ROWS, [FieldCheck("no_such_check", "code")])

    def test_the_checks_never_repair_a_value(self) -> None:
        """The rows are exactly what they were after a run."""
        rows = [{"code": ""}]
        validate_rows(rows, [FieldCheck("required", "code")])
        assert rows == [{"code": ""}]
