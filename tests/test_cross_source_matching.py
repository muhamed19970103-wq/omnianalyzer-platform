"""Tests for cross-source entity matching: one entity seen through three sources.

The four outcomes the item asks for are each pinned here by name: a confirmed
match, a probable one, a conflict where the same name carries two tax numbers, and
no match at all. Around them sit the things that decide whether the outcome is
trustworthy: the Arabic and Latin keys, the exact decimals, what the adapters
report about the source they read, and the decision log that names the rule and
the confidence behind every pair.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest

import omni.analysis.cross_source as cross_source  # noqa: PLR0402 - the package is the subject
from omni.analysis.cross_source import (
    Decision,
    DecisionLog,
    EntityRecord,
    MatchEngine,
    MatchPolicy,
    SourceKind,
    SourceStamp,
    address_tokens,
    amounts_agree,
    from_database_row,
    from_excel_row,
    from_pdf_text,
    name_tokens,
    parse_amount,
    phone_key,
    token_set_score,
)
from omni.analysis.cross_source.amounts import detect_currency
from omni.analysis.cross_source.keys import identifier_key, sequence_score
from omni.analysis.cross_source.provenance_bridge import decision_provenance
from omni.core.exceptions import OmniValueError
from omni.provenance.models import Method, SourceRef
from omni.provenance.models import SourceKind as ProvenanceSourceKind

SHEET_ROW = {
    "اسم الشركة": "شركة النور للتجارة",
    "الرقم الضريبي": "123-456-789",
    "العنوان": "15 شارع الجلاء، القاهرة",
    "الهاتف": "0100 123 4567",
}
DB_ROW = {
    "company": "النور للتجارة",
    "tax_id": "123456789",
    "address": "15 شارع الجلاء القاهرة",
    "phone": "+20 100 123 4567",
}


def excel(row: dict[str, object] | None = None, **kwargs: object) -> EntityRecord:
    """Read a worksheet row with the default sheet, row and file."""
    record, _report = from_excel_row(
        row if row is not None else SHEET_ROW,
        sheet=str(kwargs.get("sheet", "العملاء")),
        row_number=int(kwargs.get("row_number", 14)),
        uri=str(kwargs.get("uri", "clients.xlsx")),
    )
    return record


def database(row: dict[str, object], key: str = "88") -> EntityRecord:
    """Read one row of the ERP customer table."""
    record, _report = from_database_row(row, uri="db://erp", table="customers", key=key)
    return record


class TestArabicAndLatinKeys:
    """The keys the comparison runs on, not the text the user sees."""

    def test_alef_and_ta_marbuta_forms_are_one_name(self) -> None:
        """«شركة الأمل» and «شركه الامل» are the same words to a reader."""
        assert name_tokens("شركة الأمل") == name_tokens("شركه الامل")

    def test_tashkeel_and_tatweel_are_ignored(self) -> None:
        """A name typed with diacritics or a stretched letter keeps its tokens."""
        assert name_tokens("مُحَمَّد") == name_tokens("محمد")
        assert name_tokens("محـــمد") == name_tokens("محمد")

    def test_arabic_indic_digits_fold_to_latin(self) -> None:
        """A tax number typed in Arabic-Indic digits is the same number."""
        assert identifier_key("tax_id", "١٢٣-٤٥٦") == "123456"
        assert identifier_key("tax_id", "123 456") == "123456"

    def test_the_legal_form_and_the_article_are_not_identity(self) -> None:
        """What is left of «شركة النور للتجارة» is what names the business."""
        assert name_tokens("شركة النور للتجارة") == ("نور", "تجاره")

    def test_reordered_and_respaced_names_score_as_one(self) -> None:
        """Spacing and word order do not make two names two names."""
        assert token_set_score("شركة النور  للتجارة", "النور للتجارة") == 1.0

    def test_latin_case_suffixes_and_symbols_are_folded(self) -> None:
        """Case, a legal suffix and an ampersand carry no identity in Latin either."""
        assert token_set_score("Al Noor Trading Co.", "AL NOOR TRADING") == 1.0
        assert token_set_score("Noor & Sons", "Noor Sons") == 1.0

    def test_a_shared_prefix_still_scores_on_characters(self) -> None:
        """The character score holds up where a longer name splits the vocabulary."""
        assert sequence_score("النور للتجارة", "النور للتجارة والاستيراد") > 0.8

    def test_a_phone_number_is_one_line_whatever_its_country_code(self) -> None:
        """``+20``, ``0020`` and a leading zero all reach the same subscriber."""
        assert phone_key("+20 100 123 4567") == phone_key("0100 123 4567")
        assert phone_key("0020-100-123-4567") == phone_key("0100 123 4567")

    def test_address_numbers_are_kept(self) -> None:
        """A building number distinguishes two shops on one street."""
        assert "15" in address_tokens("15 شارع الجلاء، القاهرة")


class TestAmountsAreExactDecimals:
    """Money is a Decimal, and a printed number is read by a stated rule."""

    def test_arabic_separators_are_read(self) -> None:
        """An Arabic statement's decimal separator is read as the decimal point."""
        reading = parse_amount("١٢٬٣٤٥٫٦٧")  # noqa: RUF001 - the separators under test
        assert reading.amount == Decimal("12345.67")
        assert isinstance(reading.amount, Decimal)

    def test_parentheses_are_a_credit(self) -> None:
        """An accountant's bracket is a minus sign."""
        assert parse_amount("(2,500.00)").amount == Decimal("-2500.00")
        assert parse_amount("2.500,00-").amount == Decimal("-2500.00")

    def test_a_european_export_is_read_the_european_way(self) -> None:
        """The last separator is the decimal one when both are printed."""
        assert parse_amount("2.500,00").amount == Decimal("2500.00")
        assert parse_amount("1,234.50").amount == Decimal("1234.50")

    def test_the_grouping_rule_is_stated_and_kept(self) -> None:
        """Three digits after a single separator is a group, not a fraction."""
        assert parse_amount("1.234").amount == Decimal("1234")
        assert parse_amount("1.2345").amount == Decimal("1.2345")
        assert parse_amount("0.500").amount == Decimal("0.500")
        assert parse_amount("1.234", grouping="decimal").amount == Decimal("1.234")

    def test_the_currency_the_text_names_is_read(self) -> None:
        """A currency word or symbol is part of the amount's meaning."""
        assert parse_amount("ج.م 1500").currency == "EGP"
        assert detect_currency("$1,000") == "USD"
        assert parse_amount("1,000", currency="sar").currency == "SAR"

    def test_text_without_a_number_is_refused(self) -> None:
        """Nothing is invented for a cell that holds no amount."""
        with pytest.raises(OmniValueError):
            parse_amount("لا يوجد مبلغ")

    def test_amounts_agree_within_a_stated_tolerance(self) -> None:
        """A piastre of rounding is agreement; two piastres is a difference."""
        assert amounts_agree(Decimal("100.00"), Decimal("100.01"))
        assert not amounts_agree(Decimal("100.00"), Decimal("100.02"))

    def test_a_record_refuses_a_float_amount(self) -> None:
        """A float amount is a rounding bug that would reach the working paper."""
        with pytest.raises(OmniValueError):
            EntityRecord(
                record_id="x",
                source=SourceStamp(kind=SourceKind.MANUAL, uri="manual"),
                amount=1.5,  # type: ignore[arg-type]
            )


class TestAdapters:
    """What each source offers, and what the report says it did not offer."""

    def test_excel_and_database_read_the_same_tax_number(self) -> None:
        """«123-456-789» in a sheet and ``123456789`` in the database are one number."""
        left, right = excel(), database(DB_ROW)
        assert left.identifier(left.identifiers[0].kind) is not None
        assert left.identifiers[0].key == right.identifiers[0].key == "123456789"

    def test_the_source_text_is_kept_exactly_as_it_was_written(self) -> None:
        """The record stores the printed value, and the key travels beside it."""
        record = excel()
        assert record.name == "شركة النور للتجارة"
        assert record.identifiers[0].raw == "123-456-789"
        assert record.raw_dict["الرقم الضريبي"] == "123-456-789"

    def test_the_report_names_the_field_that_is_missing(self) -> None:
        """A row with no name is a row that cannot be reconciled, and it says so."""
        _record, report = from_excel_row(
            {"الرقم الضريبي": "123-456-789"}, sheet="s", row_number=3, uri="a.xlsx"
        )
        assert report.found == ("tax_id",)
        assert report.missing == ("name",)
        assert report.complete is False

    def test_an_unknown_column_is_reported_not_guessed(self) -> None:
        """A column nobody recognises is listed, so a caller can map it."""
        _record, report = from_excel_row(
            {"اسم الشركة": "شركة النور", "ملاحظات": "اتصل بعد الظهر"},
            sheet="s",
            row_number=3,
            uri="a.xlsx",
        )
        assert report.unmapped_columns == ("ملاحظات",)

    def test_a_float_cell_is_read_exactly_and_flagged(self) -> None:
        """A spreadsheet number arrives as a float; it is read and reported."""
        record, report = from_excel_row(
            {"اسم الشركة": "شركة النور", "المبلغ": 1234.5},
            sheet="s",
            row_number=3,
            uri="a.xlsx",
        )
        assert record.amount == Decimal("1234.5")
        assert report.amount_from_float is True
        assert any("binary float" in warning for warning in report.warnings)

    def test_a_tax_number_stored_as_a_number_keeps_its_digits(self) -> None:
        """Excel stores identifiers as numbers; ``123456789.0`` is not a decimal."""
        record, _report = from_excel_row(
            {"اسم الشركة": "شركة النور", "الرقم الضريبي": 123456789.0},
            sheet="s",
            row_number=3,
            uri="a.xlsx",
        )
        assert record.identifiers[0].key == "123456789"

    def test_a_cell_with_no_digits_is_a_warning_not_a_crash(self) -> None:
        """A printed dash where a tax number belongs is reported, not raised."""
        record, report = from_excel_row(
            {"اسم الشركة": "شركة النور", "الرقم الضريبي": "—"},
            sheet="s",
            row_number=3,
            uri="a.xlsx",
        )
        assert record.identifiers == ()
        assert any("no comparable number" in warning for warning in report.warnings)

    def test_two_columns_for_one_field_are_reported(self) -> None:
        """The first column wins and the second is named in the report."""
        record, report = from_excel_row(
            {"اسم الشركة": "شركة النور", "name": "Al Noor"},
            sheet="s",
            row_number=3,
            uri="a.xlsx",
        )
        assert record.name == "شركة النور"
        assert any("two columns claim name" in warning for warning in report.warnings)

    def test_a_header_nobody_would_guess_is_mapped_explicitly(self) -> None:
        """A workbook the aliases do not cover is read through ``field_map``."""
        record, _report = from_excel_row(
            {"الجهة": "شركة النور للتجارة", "رقم الملف": "123-456-789"},
            sheet="s",
            row_number=3,
            uri="a.xlsx",
            field_map={"name": "الجهة", "tax_id": "رقم الملف"},
        )
        assert record.name == "شركة النور للتجارة"
        assert record.identifiers[0].key == "123456789"

    def test_an_explicit_mapping_wins_over_a_built_in_alias(self) -> None:
        """A column labelled wrongly is read the way the caller says it is."""
        record, _report = from_excel_row(
            {"الرقم الضريبي": "شركة النور للتجارة"},
            sheet="s",
            row_number=3,
            uri="a.xlsx",
            field_map={"name": "الرقم الضريبي"},
        )
        assert record.name == "شركة النور للتجارة"
        assert record.identifiers == ()

    def test_pdf_text_is_read_label_by_label(self) -> None:
        """Colon, wide gap and single space all separate a printed label from its value."""
        text = (
            "اسم الشركة: شركة النور للتجارة\n"
            "الرقم الضريبي    123-456-789\n"
            "الهاتف 0100 123 4567\n"
        )
        record, report = from_pdf_text(text, uri="invoice.pdf", page="3")
        assert record.name == "شركة النور للتجارة"
        assert record.identifiers[0].key == "123456789"
        assert record.phone_key == "001234567"
        assert report.complete is True

    def test_a_label_on_one_line_and_its_value_on_the_next(self) -> None:
        """A two-column invoice header splits across lines after extraction."""
        record, _report = from_pdf_text(
            "اسم الشركة\nشركة النور للتجارة\nالرقم الضريبي:\n123-456-789\n",  # noqa: RUF001
            uri="invoice.pdf",
        )
        assert record.name == "شركة النور للتجارة"
        assert record.identifiers[0].key == "123456789"

    def test_lines_that_name_no_field_are_counted(self) -> None:
        """An unread line is a number in the report, never a silent guess."""
        _record, report = from_pdf_text(
            "اسم الشركة: شركة النور\nفاتورة رقم 55 بتاريخ 2024\n",  # noqa: RUF001
            uri="invoice.pdf",
        )
        assert any("named no known field" in warning for warning in report.warnings)


class TestDecisions:
    """The four outcomes, and the rules that produce them."""

    def test_the_same_tax_number_confirms_across_excel_and_database(self) -> None:
        """One tax number is one legal entity, whatever the two names look like."""
        result = MatchEngine().compare(excel(), database(DB_ROW))
        assert result.decision is Decision.CONFIRMED
        assert result.rule == "identifier.tax_id.equal"
        assert result.confidence == 1.0
        assert result.source_pair == "excel->database"

    def test_the_same_entity_read_from_a_pdf_confirms_too(self) -> None:
        """The invoice prints the same number the sheet and the database hold."""
        record, _report = from_pdf_text(
            "اسم الشركة: شركة النور للتجارة\nالرقم الضريبي: 123-456-789\n",  # noqa: RUF001
            uri="invoice.pdf",
        )
        assert MatchEngine().compare(record, database(DB_ROW)).decision is Decision.CONFIRMED

    def test_a_different_tax_number_is_a_conflict_however_alike_the_names(self) -> None:
        """The name is identical and it does not matter: two numbers, two entities."""
        same_name = database({"company": "شركة النور للتجارة", "tax_id": "999-888-777"}, key="99")
        result = MatchEngine().compare(excel(), same_name)
        assert result.decision is Decision.CONFLICT
        assert result.rule == "identifier.tax_id.conflict"
        assert result.field_score == 1.0
        assert "123456789" in result.notes[0]
        assert "999888777" in result.notes[0]

    def test_a_name_alone_is_only_probable(self) -> None:
        """An identical name is a question, not a merge."""
        left, _ = from_excel_row({"اسم الشركة": "شركة النور للتجارة"}, sheet="s", row_number=1,
                                 uri="a.xlsx")
        right, _ = from_database_row({"company": "النور للتجارة"}, uri="db://erp",
                                     table="customers", key="1")
        result = MatchEngine().compare(left, right)
        assert result.decision is Decision.PROBABLE
        assert result.field_score == 1.0
        assert result.comparable_fields == 1

    def test_a_name_and_an_address_confirm_without_any_identifier(self) -> None:
        """Two fields agreeing is corroboration; one field is not."""
        left, _ = from_excel_row(
            {"اسم الشركة": "شركة النور للتجارة", "العنوان": "15 شارع الجلاء، القاهرة"},
            sheet="s",
            row_number=1,
            uri="a.xlsx",
        )
        right, _ = from_database_row(
            {"company": "النور للتجارة", "address": "15 شارع الجلاء القاهرة"},
            uri="db://erp",
            table="customers",
            key="1",
        )
        result = MatchEngine().compare(left, right)
        assert result.decision is Decision.CONFIRMED
        assert result.comparable_fields == 2

    def test_a_field_only_one_side_carries_is_not_agreement(self) -> None:
        """An empty cell cannot corroborate, so it produces no evidence at all."""
        left = excel({"اسم الشركة": "شركة النور للتجارة", "العنوان": "15 شارع الجلاء"})
        right = database({"company": "شركة النور للتجارة"})
        result = MatchEngine().compare(left, right)
        assert [item.field for item in result.evidence] == ["name"]
        assert result.decision is Decision.PROBABLE

    def test_two_unrelated_records_do_not_match(self) -> None:
        """Different names, different addresses, no shared identifier."""
        left, _ = from_excel_row({"اسم الشركة": "مخبز الأمل", "العنوان": "3 شارع الهرم"},
                                 sheet="s", row_number=1, uri="a.xlsx")
        right, _ = from_database_row({"company": "شركة الصفا للأدوات",
                                      "address": "9 شارع رمسيس"},
                                     uri="db://erp", table="customers", key="2")
        result = MatchEngine().compare(left, right)
        assert result.decision is Decision.NONE
        assert result.confidence < 0.75

    def test_a_currency_mismatch_is_not_agreement(self) -> None:
        """Two amounts in two currencies were not compared, and say so."""
        left, _ = from_excel_row({"اسم الشركة": "شركة النور", "المبلغ": "1000", "العملة": "EGP"},
                                 sheet="s", row_number=1, uri="a.xlsx")
        right, _ = from_database_row({"company": "شركة النور", "amount": "1000 USD"},
                                     uri="db://erp", table="customers", key="1")
        result = MatchEngine().compare(left, right)
        assert "amount.currency_conflict" in [item.rule for item in result.evidence]

    def test_two_candidates_within_the_tie_margin_are_flagged(self) -> None:
        """Two possible answers are not one answer."""
        left, _ = from_excel_row({"اسم الشركة": "شركة النور للتجارة"}, sheet="s", row_number=1,
                                 uri="a.xlsx")
        first, _ = from_database_row({"company": "النور للتجارة"}, uri="db://erp",
                                     table="customers", key="1")
        second, _ = from_database_row({"company": "شركة النور التجارية"}, uri="db://erp",
                                      table="customers", key="2")
        reconciliation = MatchEngine().reconcile([left, first, second])
        assert reconciliation.counts["confirmed"] == 0
        assert all(result.ambiguous for result in reconciliation.review_queue())
        assert reconciliation.entities == 3

    def test_three_records_with_one_tax_number_are_one_entity_not_a_tie(self) -> None:
        """A hard identifier is not made doubtful by a third record carrying it."""
        pdf, _report = from_pdf_text(
            "اسم الشركة: شركة النور للتجارة\nالرقم الضريبي: 123-456-789\n",  # noqa: RUF001
            uri="invoice.pdf",
        )
        reconciliation = MatchEngine().reconcile([excel(), database(DB_ROW), pdf])
        assert reconciliation.counts["confirmed"] == 3
        assert reconciliation.entities == 1
        assert len(reconciliation.clusters[0]) == 3
        assert not any(result.ambiguous for result in reconciliation.results)


class TestBlockingAndScale:
    """Comparing a set without comparing every pair."""

    def _many(self, count: int) -> list[EntityRecord]:
        records: list[EntityRecord] = []
        for index in range(count):
            record, _report = from_excel_row(
                {
                    "اسم الشركة": f"شركة رقم {index} للتجارة",
                    "الرقم الضريبي": f"{100000000 + index}",
                    "الهاتف": f"0100000{index:04d}",
                },
                sheet="s",
                row_number=index + 2,
                uri="big.xlsx",
            )
            records.append(record)
        return records

    def test_blocking_compares_far_fewer_pairs_than_the_whole_set(self) -> None:
        """A word on half the register is not a blocking key."""
        records = self._many(200)
        reconciliation = MatchEngine().reconcile(records)
        assert reconciliation.candidate_pairs < 200 * 199 // 2
        assert reconciliation.entities == 200

    def test_a_duplicate_is_still_found_among_six_hundred_records(self) -> None:
        """Cheap blocking must not lose the link it exists to find."""
        records = self._many(600)
        twin, _report = from_database_row(
            {"company": "شركة رقم 42 للتجارة", "tax_id": "100000042"},
            uri="db://erp",
            table="customers",
            key="42",
        )
        reconciliation = MatchEngine().reconcile([*records, twin])
        assert twin.record_id in reconciliation.entity_of(records[42].record_id)
        assert reconciliation.counts["confirmed"] == 1

    def test_an_oversized_block_is_counted_not_compared(self) -> None:
        """A block too large to compare is skipped and counted, never hidden."""
        records = [
            excel({"اسم الشركة": "شركة النور"}),
            database({"company": "النور للتجارة"}, key="1"),
            database({"company": "مؤسسة النور"}, key="2"),
        ]
        reconciliation = MatchEngine(MatchPolicy(max_block_size=2)).reconcile(records)
        assert reconciliation.oversized_blocks >= 1
        assert reconciliation.candidate_pairs == 0

    def test_a_record_with_no_key_at_all_is_counted(self) -> None:
        """A record made only of a legal form cannot block on anything."""
        records = [excel({"اسم الشركة": "شركة"}), database({"company": "النور"}, key="1")]
        reconciliation = MatchEngine().reconcile(records)
        assert reconciliation.unblocked_records == 1

    def test_two_records_with_the_same_id_are_refused(self) -> None:
        """The log could not tell two decisions apart, so the set is refused."""
        record = excel()
        with pytest.raises(OmniValueError):
            MatchEngine().reconcile([record, record])


class TestProvenanceAndLog:
    """Every decision says what matched, by which rule, with which confidence."""

    def test_every_decision_names_its_rule_and_confidence(self) -> None:
        """A decision without a rule is an opinion, not a finding."""
        result = MatchEngine().compare(excel(), database(DB_ROW))
        assert result.rule in result.to_dict()["rule"]
        assert 0.0 <= result.confidence <= 1.0
        assert result.rule_label_ar == "الرقم الضريبي متطابق"

    def test_the_evidence_quotes_both_original_values(self) -> None:
        """The reviewer reads the characters the two sources printed."""
        result = MatchEngine().compare(excel(), database(DB_ROW))
        tax = next(item for item in result.evidence if item.field == "tax_id")
        assert tax.left == "123-456-789"
        assert tax.right == "123456789"
        assert tax.left_key == tax.right_key == "123456789"
        assert tax.hard is True
        assert tax.weight == 0.0

    def test_the_log_is_json_and_its_counts_match(self) -> None:
        """The log is the artefact that leaves the engine, so it must serialise."""
        reconciliation = MatchEngine().reconcile([excel(), database(DB_ROW)])
        log = DecisionLog.from_reconciliation(
            reconciliation, created_at="2026-12-09T14:00:00+00:00"
        )
        payload = json.loads(log.to_json())
        assert payload["counts"] == {"confirmed": 1, "probable": 0, "conflict": 0, "none": 0}
        assert payload["policy_fingerprint"] == reconciliation.policy.fingerprint()
        assert payload["decisions"][0]["evidence"][0]["rule"].startswith("identifier.")

    def test_the_log_is_reproducible(self) -> None:
        """The same records under the same policy produce the same decisions."""
        first = MatchEngine().reconcile([excel(), database(DB_ROW)])
        second = MatchEngine().reconcile([excel(), database(DB_ROW)])
        assert [item.to_dict() for item in first.results] == [
            item.to_dict() for item in second.results
        ]
        assert first.explain() == second.explain()

    def test_the_policy_fingerprint_follows_the_policy(self) -> None:
        """Two policies that decide differently must not share a fingerprint."""
        default = MatchPolicy()
        stricter = MatchPolicy(probable_threshold=0.6)
        assert default.fingerprint() == MatchPolicy().fingerprint()
        assert default.fingerprint() != stricter.fingerprint()

    def test_policy_thresholds_are_validated(self) -> None:
        """A policy whose bands overlap would make the decision meaningless."""
        with pytest.raises(OmniValueError):
            MatchPolicy(confirm_threshold=0.5, probable_threshold=0.8)
        with pytest.raises(OmniValueError):
            MatchPolicy(confirm_threshold=1.5)

    def _source(self, source_id: str, uri: str) -> SourceRef:
        return SourceRef(
            source_id=source_id,
            kind=ProvenanceSourceKind.FILE,
            uri=uri,
            sha256="a" * 64,
            size_bytes=1024,
            captured_at=datetime(2026, 12, 9, tzinfo=UTC),
        )

    def test_a_confirmed_decision_becomes_a_provenance_record(self) -> None:
        """The project's own provenance contract accepts the decision as a value."""
        result = MatchEngine().compare(excel(), database(DB_ROW))
        provenance = decision_provenance(
            result,
            left_ref=self._source("src-1", "file:///clients.xlsx"),
            right_ref=self._source("src-2", "db://erp/customers"),
            lineage_node_id="lin-1",
            created_at=datetime(2026, 12, 9, tzinfo=UTC),
        )
        assert provenance.method.name is Method.JOIN
        assert len(provenance.sources) == 2
        assert provenance.confidence.score == 1.0
        assert provenance.needs_review() is False
        trace = provenance.one_click_trace()
        assert trace["transformations"] == ["cross_source.identifier.tax_id.equal"]

    def test_a_probable_decision_is_flagged_for_review(self) -> None:
        """A question is not a finding, and the provenance record says so."""
        left, _ = from_excel_row({"اسم الشركة": "شركة النور للتجارة"}, sheet="s", row_number=1,
                                 uri="a.xlsx")
        right, _ = from_database_row({"company": "النور للتجارة"}, uri="db://erp",
                                     table="customers", key="1")
        result = MatchEngine().compare(left, right)
        provenance = decision_provenance(
            result,
            left_ref=self._source("src-1", "file:///a.xlsx"),
            right_ref=self._source("src-2", "db://erp/customers"),
            lineage_node_id="lin-2",
        )
        assert provenance.needs_review() is True

    def test_two_sides_of_one_source_are_refused(self) -> None:
        """A match between a row and itself is not a join of two sources."""
        result = MatchEngine().compare(excel(), database(DB_ROW))
        with pytest.raises(OmniValueError):
            decision_provenance(
                result,
                left_ref=self._source("src-1", "file:///clients.xlsx"),
                right_ref=self._source("src-1", "file:///clients.xlsx"),
                lineage_node_id="lin-3",
            )


class TestModuleBoundaries:
    """The module stays inside its layer and away from the interface."""

    def test_the_module_imports_nothing_from_the_interface(self) -> None:
        """A data layer that imports Qt cannot be tested without a screen."""
        package = Path(__file__).resolve().parents[1] / "src" / "omni" / "analysis" / "cross_source"
        for module in sorted(package.glob("*.py")):
            text = module.read_text(encoding="utf-8")
            assert "omni.ui" not in text, module.name
            assert "PySide6" not in text, module.name

    def test_the_package_declares_its_public_surface(self) -> None:
        """What a screen or a script imports is named in one place."""
        for name in cross_source.__all__:
            assert hasattr(cross_source, name), name
