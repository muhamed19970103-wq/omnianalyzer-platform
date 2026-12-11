"""Tests for the OFX, MT940 and CAMT.053 statement readers."""

from __future__ import annotations

import sys
from decimal import Decimal
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

import corpus_bank
from omni.readers.bank import (
    detect_statement_format,
    read_camt,
    read_mt940,
    read_ofx,
    read_statement_file,
)
from omni.readers.ooxml import ReaderError


@pytest.fixture(scope="module")
def corpus(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Path]:
    """Corpus."""
    return corpus_bank.build(tmp_path_factory.mktemp("bank"))


class TestOfx:
    """TestOfx."""

    def test_sgml_statement(self, corpus: dict[str, Path]) -> None:
        """Sgml statement."""
        statement = read_ofx(corpus["ofx_sgml"])
        assert statement.fmt == "ofx"
        assert statement.account == "1234567890"
        assert statement.currency == "EGP"
        assert len(statement.lines) == 2
        assert statement.lines[0].direction == "debit"
        assert statement.lines[0].amount == Decimal("1500.00")
        assert statement.lines[0].counterparty == "ACME SUPPLIES"
        assert statement.lines[0].reference == "F1"
        assert statement.lines[0].value_date == "2026-01-02"

    def test_movement_and_closing_balance(self, corpus: dict[str, Path]) -> None:
        """Movement and closing balance."""
        statement = read_ofx(corpus["ofx_sgml"])
        assert statement.movement() == Decimal("1000.00")
        assert statement.closing_balance == Decimal("3500.00")
        assert statement.balance_matches() is None

    def test_xml_variant(self, corpus: dict[str, Path]) -> None:
        """Xml variant."""
        statement = read_ofx(corpus["ofx_xml"])
        assert statement.currency == "USD"
        assert statement.account == "99887766"
        assert [line.signed() for line in statement.lines] == [
            Decimal("-250.75"),
            Decimal("1000.00"),
        ]


class TestMt940:
    """TestMt940."""

    def test_balances_are_decimal(self, corpus: dict[str, Path]) -> None:
        """Balances are decimal."""
        statement = read_mt940(corpus["mt940"])
        assert statement.opening_balance == Decimal("5000.00")
        assert statement.closing_balance == Decimal("6000.00")
        assert statement.currency == "EGP"
        assert statement.account == "1234567890"

    def test_lines_add_up_to_the_closing_balance(self, corpus: dict[str, Path]) -> None:
        """Lines add up to the closing balance."""
        statement = read_mt940(corpus["mt940"])
        assert len(statement.lines) == 2
        assert statement.movement() == Decimal("1000.00")
        assert statement.balance_matches() is True
        assert statement.balance_delta() == Decimal("0.00")

    def test_reference_and_description(self, corpus: dict[str, Path]) -> None:
        """Reference and description."""
        statement = read_mt940(corpus["mt940"])
        assert statement.lines[0].type_code == "NTRF"
        assert statement.lines[0].reference == "NONREF//INV42"
        assert statement.lines[0].description == "ACME SUPPLIES INVOICE 42"
        assert statement.lines[1].direction == "credit"

    def test_a_wrong_total_is_caught(self, corpus: dict[str, Path]) -> None:
        """A wrong total is caught."""
        statement = read_mt940(corpus["mt940_bad"])
        assert statement.balance_matches() is False
        assert statement.balance_delta() == Decimal("0.01")


class TestCamt:
    """TestCamt."""

    def test_balances_and_entries(self, corpus: dict[str, Path]) -> None:
        """Balances and entries."""
        statement = read_camt(corpus["camt"])
        assert statement.fmt == "camt.053"
        assert statement.account == "EG380019000500000000263180002"
        assert statement.opening_balance == Decimal("5000.00")
        assert statement.closing_balance == Decimal("6000.00")
        assert statement.balance_matches() is True
        assert len(statement.lines) == 2
        assert statement.lines[0].counterparty == "ACME SUPPLIES"
        assert statement.lines[0].description == "invoice 42"
        assert statement.lines[0].reference == "CAMT1"
        assert statement.lines[0].currency == "EGP"


class TestDispatch:
    """TestDispatch."""

    def test_formats_are_detected(self, corpus: dict[str, Path]) -> None:
        """Formats are detected."""
        assert detect_statement_format(corpus["ofx_sgml"]) == "ofx"
        assert detect_statement_format(corpus["mt940"]) == "mt940"
        assert detect_statement_format(corpus["camt"]) == "camt"

    def test_dispatch_reads_each_format(self, corpus: dict[str, Path]) -> None:
        """Dispatch reads each format."""
        assert read_statement_file(corpus["camt"]).fmt == "camt.053"
        assert read_statement_file(corpus["mt940"]).fmt == "mt940"

    def test_unknown_statement_is_reported(self, corpus: dict[str, Path]) -> None:
        """Unknown statement is reported."""
        with pytest.raises(ReaderError) as error:
            read_statement_file(corpus["unknown"])
        assert error.value.code == "OMNI-RDR-054"

    def test_bad_amount_is_reported(self, tmp_path: Path) -> None:
        """Bad amount is reported."""
        target = tmp_path / "bad.mt940"
        target.write_text(
            ":20:REF\n:25:1/EGP\n:60F:C260101EGP1000,00\n:61:2601020102Dabc,00NTRF\n:62F:C260131EGP0,00\n",
            encoding="utf-8",
        )
        with pytest.raises(ReaderError) as error:
            read_mt940(target)
        assert error.value.code in {"OMNI-RDR-058", "OMNI-RDR-051"}
