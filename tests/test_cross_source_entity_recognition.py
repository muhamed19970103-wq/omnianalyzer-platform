"""Reading a client's file as the client wrote it, with no mapping typed by hand.

The adapters know a fixed list of column names, and a real workbook is never exactly
that list: ``Company`` is capitalised, a header carries an extra word («الرقم الضريبي
للعميل»), and a scanned invoice loses the label before it loses the number. Each of
those used to cost the user a step - a `field_map` argument, or a column renamed by
hand - and a step the user has to take is a step the user skips.

So the reader now folds case, reads a header by resemblance when one field clearly
wins, and reads an identifier by its shape when no label survived. The other half of
the contract is here too: when the evidence is a tie, or when two numbers fit, the
field stays empty and the report says so. A guess in this layer becomes a wrong merge
three layers up.
"""

from __future__ import annotations

from omni.analysis.cross_source import (
    Decision,
    MatchEngine,
    from_database_row,
    from_excel_row,
    from_pdf_text,
)


class TestAColumnHeaderAsTheClientWroteIt:
    """The header of a real export is read without a mapping typed by hand."""

    def test_a_capitalised_latin_header_is_the_same_header(self) -> None:
        """Company/Tax ID are the same headers as company/tax_id."""
        record, report = from_excel_row(
            {
                "Company": "Al Noor Trading",
                "Tax ID": "111-111-111",
                "Phone": "0100 123 4567",
                "Email": "info@alnoor.co",
            },
            sheet="S",
            row_number=2,
            uri="clients.xlsx",
        )
        assert record.name == "Al Noor Trading"
        assert record.phone == "0100 123 4567"
        assert record.email == "info@alnoor.co"
        assert [item.raw for item in record.identifiers] == ["111-111-111"]
        assert report.unmapped_columns == ()

    def test_a_header_with_an_extra_word_is_read_as_its_field(self) -> None:
        """An Arabic header with a possessive suffix still names its field."""
        record, report = from_excel_row(
            {
                "اسم العميل بالكامل": "شركة النور للتجارة",
                "الرقم الضريبي للعميل": "222-222-222",
                "رقم الموبايل": "0111 222 3333",
                "السجل التجارى": "12345",
            },
            sheet="S",
            row_number=3,
            uri="clients.xlsx",
        )
        assert record.name == "شركة النور للتجارة"
        assert record.phone == "0111 222 3333"
        assert {item.kind.value for item in record.identifiers} == {
            "tax_id",
            "commercial_registry",
        }
        assert report.unmapped_columns == ()

    def test_a_header_read_by_resemblance_is_reported_as_such(self) -> None:
        """The column is named in the report so the reader can check it."""
        _record, report = from_excel_row(
            {"الرقم الضريبي للعميل": "222-222-222"}, sheet="S", row_number=3, uri="clients.xlsx"
        )
        assert report.inferred == ("الرقم الضريبي للعميل",)
        assert any("resemblance" in warning for warning in report.warnings)
        assert any(
            warning.startswith("inferred_column:الرقم الضريبي للعميل=tax_id | ")
            for warning in report.warnings
        )

    def test_a_header_that_fits_two_fields_is_left_unmapped(self) -> None:
        """A tie is not resolved by picking one of the two."""
        record, report = from_excel_row(
            {"الضريبي": "222-222-222"}, sheet="S", row_number=4, uri="clients.xlsx"
        )
        assert record.identifiers == ()
        assert report.unmapped_columns == ("الضريبي",)
        assert report.inferred == ()

    def test_an_exact_header_is_not_reported_as_inferred(self) -> None:
        """Only a resemblance-read column counts as inferred."""
        _record, report = from_excel_row(
            {"tax_id": "222-222-222"}, sheet="S", row_number=5, uri="clients.xlsx"
        )
        assert report.inferred == ()

    def test_two_columns_claiming_one_field_are_reported_as_such(self) -> None:
        """The column that lost is named, so the reader knows a value was left out."""
        record, report = from_excel_row(
            {"tax_id": "111-111-111", "الرقم الضريبي": "222-222-222"},
            sheet="S",
            row_number=7,
            uri="clients.xlsx",
        )
        assert [item.raw for item in record.identifiers] == ["111-111-111"]
        assert any(
            warning.startswith("duplicate_field:tax_id=tax_id,") and "the first was used" in warning
            for warning in report.warnings
        )

    def test_a_mapping_the_caller_gave_still_wins(self) -> None:
        """An explicit field_map overrides every other reading."""
        record, _report = from_excel_row(
            {"رقم داخلي": "333-333-333"},
            sheet="S",
            row_number=6,
            uri="clients.xlsx",
            field_map={"tax_id": "رقم داخلي"},
        )
        assert [item.raw for item in record.identifiers] == ["333-333-333"]


class TestAnIdentifierReadByItsShape:
    """A scanned page loses the label before it loses the number."""

    def test_the_numbers_are_read_when_no_label_survived(self) -> None:
        """Tax id, phone and email are recovered from an unlabelled page."""
        record, report = from_pdf_text(
            "شركة النور للتجارة\n111-111-111\n0100 123 4567\ninfo@alnoor.co",
            uri="invoices.pdf",
            page="2",
        )
        assert [item.raw for item in record.identifiers] == ["111-111-111"]
        assert record.phone == "01001234567"
        assert record.email == "info@alnoor.co"
        assert set(report.inferred) == {"tax_id", "phone", "email"}

    def test_every_value_read_by_shape_says_where_it_came_from(self) -> None:
        """The warning names the line the value was read from."""
        _record, report = from_pdf_text("111-111-111", uri="invoices.pdf")
        assert any("by its shape on line 1" in warning for warning in report.warnings)
        assert any(
            warning.startswith("inferred_shape:tax_id=111-111-111@1 | ")
            for warning in report.warnings
        )

    def test_two_numbers_of_one_shape_are_not_guessed(self) -> None:
        """Two candidates of one shape leave the field empty."""
        record, report = from_pdf_text("111-111-111\n222-222-222", uri="invoices.pdf")
        assert record.identifiers == ()
        assert report.inferred == ()

    def test_a_number_printed_as_money_is_not_read_as_a_tax_number(self) -> None:
        """An amount is never read as an identifier."""
        record, report = from_pdf_text("المجموع 123456789.00 ج.م", uri="invoices.pdf")
        assert record.identifiers == ()
        assert report.inferred == ()

    def test_a_long_reference_number_is_not_read_as_a_phone(self) -> None:
        """Length and prefix decide whether digits are a mobile number."""
        record, _report = from_pdf_text("فاتورة 1234567890123", uri="invoices.pdf")
        assert record.phone == ""

    def test_the_report_carries_the_inferred_fields(self) -> None:
        """to_dict exposes what was inferred, for the screen."""
        _record, report = from_pdf_text("111-111-111", uri="invoices.pdf")
        assert report.to_dict()["inferred"] == ["tax_id"]


class TestTheReadingReachesTheMatch:
    """What was read this way reconciles against a labelled row, with no setup."""

    def test_an_inferred_tax_number_matches_a_labelled_one(self) -> None:
        """The reading reaches a confirmed match with no setup."""
        scanned, _scan_report = from_pdf_text(
            "شركة النور للتجارة\n15 شارع الجلاء القاهرة\n111-111-111", uri="invoices.pdf"
        )
        stored, _stored_report = from_database_row(
            {
                "company": "النور للتجارة",
                "tax_id": "111111111",
                "address": "15 شارع الجلاء القاهرة",
            },
            uri="db://erp",
            table="customers",
            key="88",
        )
        decision = MatchEngine().compare(scanned, stored)
        assert decision.decision is Decision.CONFIRMED
        assert decision.rule == "identifier.tax_id.equal"
