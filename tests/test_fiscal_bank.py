"""Known-answer tests for bank reconciliation on an Egyptian-shaped statement."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from omni.fiscal.bank import (
    BookLine,
    generate_statement,
    parse_statement_rows,
    reconcile,
)


def _statement_rows() -> list[dict[str, str]]:
    return [
        {"date": "01/01/2026", "amount": "50000.00", "description": "رصيد افتتاحي"},
        {
            "date": "05/01/2026",
            "reference": "TRF-1",
            "credit": "12000.00",
            "debit": "",
            "description": "تحصيل عميل",
        },
        {
            "date": "07/01/2026",
            "reference": "CHQ-9",
            "debit": "3000.00",
            "credit": "",
            "description": "شيك مورد",
        },
        {
            "date": "20/01/2026",
            "reference": "FEE-1",
            "debit": "150.00",
            "credit": "",
            "description": "مصاريف بنكية",
        },
        {
            "date": "28/01/2026",
            "reference": "TRF-2",
            "credit": "8000.00",
            "debit": "",
            "description": "تحويل عميل",
        },
        {"date": "31/01/2026", "amount": "66850.00", "description": "رصيد ختامي"},
    ]


def _book_lines() -> list[BookLine]:
    return [
        BookLine(date(2026, 1, 5), "TRF-1", debit=Decimal("12000.00"), credit=Decimal("0")),
        BookLine(date(2026, 1, 8), "CHQ-9", debit=Decimal("0"), credit=Decimal("3000.00")),
        BookLine(date(2026, 1, 29), "TRF-2", debit=Decimal("8000.00"), credit=Decimal("0")),
    ]


class TestParsing:
    """The statement is split into movements and balances, and nothing else."""

    def test_balances_are_separate(self) -> None:
        """Two balance rows come out as balances, four as movements."""
        movements, balances = parse_statement_rows(_statement_rows())
        assert len(movements) == 4
        assert [row.kind for row in balances] == ["opening", "closing"]
        assert balances[0].balance == Decimal("50000.00")
        assert balances[1].balance == Decimal("66850.00")

    def test_balance_row_is_never_matched(self) -> None:
        """A balance row cannot appear in the movement pool."""
        movements, _ = parse_statement_rows(_statement_rows())
        assert all("رصيد" not in line.description for line in movements)

    def test_both_columns_filled_is_refused(self) -> None:
        """A row with debit and credit both set is ambiguous and refused."""
        rows = [{"date": "05/01/2026", "debit": "10", "credit": "10"}]
        with pytest.raises(ValueError, match="both a debit and a credit"):
            parse_statement_rows(rows)

    def test_no_amount_is_refused(self) -> None:
        """A movement with no amount cannot be reconciled."""
        with pytest.raises(ValueError, match="no amount"):
            parse_statement_rows([{"date": "05/01/2026", "reference": "X"}])

    def test_bad_date_is_refused(self) -> None:
        """A date that is not day/month/year is refused with its value."""
        with pytest.raises(ValueError, match="not day/month/year"):
            parse_statement_rows([{"date": "2026/13/45", "debit": "1"}])


class TestReconciliation:
    """The reconciliation reaches zero when the differences are explained."""

    def test_known_answer(self) -> None:
        """Opening 50,000, book 17,000, one fee of 150, closing 66,850 reconciles."""
        movements, balances = parse_statement_rows(_statement_rows())
        result = reconcile(movements, _book_lines(), book_balance="67000.00", balances=balances)
        assert result.opening == Decimal("50000.00")
        assert result.closing == Decimal("66850.00")
        assert result.difference == Decimal("0.00")
        assert result.is_reconciled

    def test_matches_by_reference_first(self) -> None:
        """TRF-1 is matched by its reference, not by amount coincidence."""
        movements, balances = parse_statement_rows(_statement_rows())
        result = reconcile(movements, _book_lines(), book_balance="67000.00", balances=balances)
        methods = {item.statement.reference: item.method for item in result.matches}
        assert methods["TRF-1"] == "reference"
        assert methods["CHQ-9"] == "reference"

    def test_statement_only_is_the_fee(self) -> None:
        """Only the bank fee has no book entry."""
        movements, balances = parse_statement_rows(_statement_rows())
        result = reconcile(movements, _book_lines(), book_balance="67000.00", balances=balances)
        assert [line.reference for line in result.statement_only] == ["FEE-1"]
        assert result.book_only == ()

    def test_a_penny_difference_is_reported_exactly(self) -> None:
        """A one-piastre gap shows as 0.01, not as reconciled."""
        movements, balances = parse_statement_rows(_statement_rows())
        result = reconcile(movements, _book_lines(), book_balance="67000.01", balances=balances)
        assert result.difference == Decimal("0.01")
        assert not result.is_reconciled
        assert result.to_dict()["difference"] == "0.01"

    def test_book_only_line_is_kept(self) -> None:
        """A cheque written but not yet cleared stays on the book side."""
        movements, balances = parse_statement_rows(_statement_rows())
        book = [
            *_book_lines(),
            BookLine(date(2026, 1, 30), "CHQ-10", debit=Decimal("0"), credit=Decimal("500.00")),
        ]
        result = reconcile(movements, book, book_balance="66500.00", balances=balances)
        assert [line.reference for line in result.book_only] == ["CHQ-10"]
        assert result.difference == Decimal("0.00")

    def test_day_window_is_declared_and_used(self) -> None:
        """A ten-day gap matches only when the window is wide enough."""
        movements, balances = parse_statement_rows(_statement_rows())
        book = [
            BookLine(date(2026, 1, 5), "", debit=Decimal("12000.00"), credit=Decimal("0")),
            BookLine(date(2026, 1, 8), "", debit=Decimal("0"), credit=Decimal("3000.00")),
            BookLine(date(2026, 1, 29), "", debit=Decimal("8000.00"), credit=Decimal("0")),
        ]
        tight = reconcile(movements, book, book_balance="67000.00", balances=balances, day_window=0)
        wide = reconcile(movements, book, book_balance="67000.00", balances=balances, day_window=10)
        assert len(tight.statement_only) == 3
        assert len(wide.statement_only) == 1

    def test_negative_window_is_refused(self) -> None:
        """A negative window is a mistake and is refused."""
        with pytest.raises(ValueError, match="cannot be negative"):
            reconcile([], [], book_balance="0", day_window=-1)


class TestGeneratedStatement:
    """A generated statement says so, in its own first line."""

    def test_header_declares_generated(self) -> None:
        """The first line says the statement is generated and not a bank document."""
        text = generate_statement(
            opening="50000.00",
            movements=[("05/01/2026", "TRF-1", "0", "12000.00")],
            closing="62000.00",
        )
        assert text.splitlines()[0].startswith("# كشف حساب مولّد")
        assert "ليس مستندًا بنكيًا حقيقيًا" in text

    def test_round_trips_through_the_parser(self) -> None:
        """The generated statement parses back to the same numbers."""
        text = generate_statement(
            opening="50000.00",
            movements=[
                ("05/01/2026", "TRF-1", "0", "12000.00"),
                ("07/01/2026", "CHQ-9", "3000.00", "0"),
            ],
            closing="59000.00",
        )
        rows = []
        for line in text.splitlines():
            if line.startswith("#") or line.startswith("التاريخ"):
                continue
            day, reference, debit, credit, description = line.split(",")
            rows.append(
                {
                    "date": day,
                    "reference": reference,
                    "debit": debit,
                    "credit": credit,
                    "description": description,
                }
            )
        movements, balances = parse_statement_rows(rows)
        assert len(movements) == 2
        assert balances[-1].balance == Decimal("59000.00")
