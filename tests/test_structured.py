"""Tests for the JSON, XBRL, UBL and SAF-T readers."""

from __future__ import annotations

import sys
from decimal import Decimal
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

import corpus_structured
from omni.readers.ooxml import ReaderError
from omni.readers.structured import (
    detect_kind,
    read_generic_xml,
    read_json,
    read_saft,
    read_structured,
    read_ubl,
    read_xbrl,
)


@pytest.fixture(scope="module")
def corpus(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Path]:
    """Corpus."""
    return corpus_structured.build(tmp_path_factory.mktemp("structured"))


class TestJson:
    """TestJson."""

    def test_records_come_from_the_invoice_array(self, corpus: dict[str, Path]) -> None:
        """Records come from the invoice array."""
        document = read_json(corpus["json"])
        assert len(document.records) == 3
        assert document.record_path == "$.invoices"
        assert document.root_kind == "object"

    def test_money_is_exact_not_float(self, corpus: dict[str, Path]) -> None:
        """Money is exact not float."""
        document = read_json(corpus["json"])
        amount = document.records[0]["amount"]
        assert isinstance(amount, Decimal)
        assert str(amount) == "1234567890.12"
        assert document.records[0]["tax"] == Decimal("0.1")

    def test_money_fields_are_listed(self, corpus: dict[str, Path]) -> None:
        """Money fields are listed."""
        document = read_json(corpus["json"])
        assert document.money_fields() == ["amount", "tax"]
        assert document.decimals_seen == 6

    def test_top_level_array_is_records(self, corpus: dict[str, Path]) -> None:
        """Top level array is records."""
        document = read_json(corpus["json_array"])
        assert document.root_kind == "array"
        assert document.record_path == "$"
        assert len(document.records) == 2

    def test_broken_json_is_reported(self, corpus: dict[str, Path]) -> None:
        """Broken json is reported."""
        with pytest.raises(ReaderError) as error:
            read_json(corpus["json_bad"])
        assert error.value.code == "OMNI-RDR-044"
        assert "line" in error.value.context

    def test_missing_file_is_reported(self, tmp_path: Path) -> None:
        """Missing file is reported."""
        with pytest.raises(ReaderError) as error:
            read_json(tmp_path / "absent.json")
        assert error.value.code == "OMNI-RDR-040"


class TestXbrl:
    """TestXbrl."""

    def test_facts_and_contexts(self, corpus: dict[str, Path]) -> None:
        """Facts and contexts."""
        document = read_xbrl(corpus["xbrl"])
        assert len(document.facts) == 4
        assert set(document.contexts) == {"c1", "c2"}
        assert document.contexts["c1"].period_start == "2025-01-01"
        assert document.contexts["c2"].instant == "2025-12-31"

    def test_numeric_facts_are_decimal(self, corpus: dict[str, Path]) -> None:
        """Numeric facts are decimal."""
        document = read_xbrl(corpus["xbrl"])
        revenue = next(fact for fact in document.facts if fact.concept == "Revenue")
        assert revenue.numeric == Decimal("1234567890.12")
        assert revenue.unit_ref == "u-egp"
        assert revenue.decimals == "-3"

    def test_monetary_facts_are_the_ones_with_a_unit(self, corpus: dict[str, Path]) -> None:
        """Monetary facts are the ones with a unit."""
        document = read_xbrl(corpus["xbrl"])
        assert [fact.concept for fact in document.monetary_facts()] == [
            "Revenue",
            "ProfitLoss",
            "CashAndCashEquivalents",
        ]
        assert document.units["u-egp"] == "iso4217:EGP"


class TestUbl:
    """TestUbl."""

    def test_header_and_parties(self, corpus: dict[str, Path]) -> None:
        """Header and parties."""
        invoice = read_ubl(corpus["ubl"])
        assert invoice.kind == "Invoice"
        assert invoice.invoice_id == "INV-2026-0042"
        assert invoice.issue_date == "2026-02-01"
        assert invoice.currency == "EGP"
        assert invoice.supplier == "Nile Trading LLC"
        assert invoice.supplier_tax_id == "EG-100-200-300"
        assert invoice.customer == "Acme Industries"

    def test_lines_carry_exact_amounts(self, corpus: dict[str, Path]) -> None:
        """Lines carry exact amounts."""
        invoice = read_ubl(corpus["ubl"])
        assert [line.name for line in invoice.lines] == ["Steel bar 12mm", "Steel bar 8mm"]
        assert invoice.lines[0].quantity == Decimal("12.5")
        assert invoice.lines[0].unit_code == "KGM"
        assert invoice.line_sum == Decimal("1650.00")
        assert invoice.tax_total == Decimal("231.00")
        assert invoice.payable == Decimal("1881.00")
        assert invoice.totals_consistent()


class TestSafT:
    """TestSafT."""

    def test_header(self, corpus: dict[str, Path]) -> None:
        """Header."""
        document = read_saft(corpus["saft"])
        assert document.audit_version == "1.01_01"
        assert document.tax_registration == "5412345678"
        assert document.currency == "EGP"

    def test_invoices_and_totals(self, corpus: dict[str, Path]) -> None:
        """Invoices and totals."""
        document = read_saft(corpus["saft"])
        assert len(document.invoices) == 2
        assert document.invoices[0].invoice_no == "FT 2026/1"
        assert document.invoices[1].line_count == 2
        assert document.invoices[1].gross_total == Decimal("855.00")
        assert document.sum_gross() == Decimal("1995.00")


class TestDispatch:
    """TestDispatch."""

    def test_kind_detection(self, corpus: dict[str, Path]) -> None:
        """Kind detection."""
        assert detect_kind(corpus["json"]) == "json"
        assert detect_kind(corpus["xbrl"]) == "xbrl"
        assert detect_kind(corpus["ubl"]) == "ubl"
        assert detect_kind(corpus["saft"]) == "saft"

    def test_dispatch_fills_the_matching_branch(self, corpus: dict[str, Path]) -> None:
        """Dispatch fills the matching branch."""
        document = read_structured(corpus["ubl"])
        assert document.kind == "ubl"
        assert document.ubl is not None
        assert document.xbrl is None

    def test_plain_xml_is_read_as_xml(self, corpus: dict[str, Path]) -> None:
        """A document outside the known vocabularies is read as plain XML."""
        assert detect_kind(corpus["xml"]) == "xml"
        assert detect_kind(corpus["unknown_xml"]) == "xml"

    def test_plain_xml_shape_and_rows(self, corpus: dict[str, Path]) -> None:
        """The root, the element count and the repeated rows come out."""
        document = read_generic_xml(corpus["xml"])
        assert document.root_tag == "catalog"
        assert document.namespace == "urn:example:catalog"
        assert document.repeated_tag == "book"
        assert document.element_count == 12
        assert document.max_depth == 4
        assert document.records[0]["title"] == "Alpha"
        assert document.records[0]["author.name"] == "Nour"
        assert document.records[1]["price"] == "80.00"

    def test_unsupported_extension_is_reported(self, tmp_path: Path) -> None:
        """Unsupported extension is reported."""
        target = tmp_path / "data.txt"
        target.write_text("x", encoding="utf-8")
        with pytest.raises(ReaderError) as error:
            detect_kind(target)
        assert error.value.code == "OMNI-RDR-046"
