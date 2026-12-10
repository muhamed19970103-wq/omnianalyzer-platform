"""The entity a reconciliation hands to a report: who it is, from where, how sure.

A report cannot quote ``clusters`` - a tuple of record ids says nothing to a reader
and nothing to an auditor. It needs the entity: every name the sources used, the file
and row each sighting came from, the hard identifiers as they were printed, the pair
decisions that bound the members, and one confidence a reviewer can weigh. This file
pins that shape, and pins that a ``probable`` merge never arrives looking confirmed.
"""

from __future__ import annotations

import itertools
import json

from omni.analysis.cross_source import (
    Decision,
    DecisionLog,
    EntityRecord,
    MatchEngine,
    MatchPolicy,
    from_database_row,
    from_excel_row,
    from_pdf_text,
)

_TAX = "111111111"
_NAME = "شركة النور للتجارة"
_ADDRESS = "15 شارع الجلاء، القاهرة"
_PHONE = "0100 123 4567"


def _excel(record_id: str = "excel", tax: str = _TAX, address: str = _ADDRESS) -> EntityRecord:
    """One sighting as a worksheet row."""
    record, _report = from_excel_row(
        {
            "اسم الشركة": _NAME,
            "الرقم الضريبي": "-".join((tax[0:3], tax[3:6], tax[6:9])) if tax else "",
            "العنوان": address,
            "الهاتف": _PHONE,
        },
        sheet="العملاء",
        row_number=14,
        uri="clients.xlsx",
        record_id=record_id,
    )
    return record


def _pdf(record_id: str = "pdf") -> EntityRecord:
    """The same sighting as the text a scanned invoice produced."""
    record, _report = from_pdf_text(
        f"اسم الشركة: النور للتجارة\nالعنوان: {_ADDRESS}\nالهاتف: +20 {_PHONE[1:]}",
        uri="invoices.pdf",
        page="3",
        record_id=record_id,
    )
    return record


def _database(
    record_id: str = "database", tax: str = _TAX, address: str = _ADDRESS, phone: str = _PHONE
) -> EntityRecord:
    """The same sighting as a row an ERP cursor returned."""
    row: dict[str, object] = {"company": _NAME, "address": address, "phone": phone}
    if tax:
        row["tax_id"] = tax
    record, _report = from_database_row(
        row, uri="db://erp", table="customers", key="88", record_id=record_id
    )
    return record


class TestTheEntityAReportQuotes:
    """One customer through three sources is one entity with three places attached."""

    def test_the_entity_carries_every_sighting_with_its_place(self) -> None:
        """The entity carries every sighting with its place."""
        reconciliation = MatchEngine().reconcile([_excel(), _pdf(), _database()])
        assert len(reconciliation.entity_details) == 1
        entity = reconciliation.entity_details[0]
        assert entity.size == 3
        assert sorted(entity.sources) == ["database", "excel", "pdf"]
        assert {member.uri for member in entity.members} == {
            "clients.xlsx",
            "invoices.pdf",
            "db://erp",
        }

    def test_every_spelling_the_sources_used_is_kept(self) -> None:
        """Every spelling the sources used is kept."""
        entity = MatchEngine().reconcile([_excel(), _pdf(), _database()]).entity_details[0]
        assert _NAME in entity.names
        assert "النور للتجارة" in entity.names

    def test_the_hard_identifier_is_kept_as_the_source_printed_it(self) -> None:
        """The hard identifier is kept as the source printed it."""
        entity = MatchEngine().reconcile([_excel(), _pdf(), _database()]).entity_details[0]
        printed = dict(entity.hard_identifiers)["tax_id"]
        assert "111-111-111" in printed
        assert _TAX in printed

    def test_a_binding_names_the_rule_and_the_degree(self) -> None:
        """A binding names the rule and the degree."""
        entity = MatchEngine().reconcile([_excel(), _pdf(), _database()]).entity_details[0]
        assert entity.bindings
        assert {binding.decision for binding in entity.bindings} == {Decision.CONFIRMED.value}
        assert all(binding.rule for binding in entity.bindings)
        assert entity.confidence == 1.0
        assert entity.needs_review is False

    def test_the_entity_is_reachable_from_one_record_id(self) -> None:
        """The entity is reachable from one record id."""
        reconciliation = MatchEngine().reconcile([_excel(), _pdf(), _database()])
        entity = reconciliation.entity_detail("pdf")
        assert entity is not None
        assert entity.record_ids == ("database", "excel", "pdf")

    def test_the_entity_id_does_not_depend_on_the_order_of_the_sources(self) -> None:
        """The entity id does not depend on the order of the sources."""
        records = [_excel(), _pdf(), _database()]
        seen = {
            MatchEngine().reconcile(list(order)).entity_details[0].entity_id
            for order in itertools.permutations(records)
        }
        assert len(seen) == 1

    def test_the_entity_serialises_for_a_report(self) -> None:
        """The entity serialises for a report."""
        entity = MatchEngine().reconcile([_excel(), _pdf(), _database()]).entity_details[0]
        payload = entity.to_dict()
        assert payload["size"] == 3
        assert payload["members"][0]["source_kind"]
        assert json.loads(json.dumps(payload, ensure_ascii=False))["entity_id"] == entity.entity_id


class TestAProbableMergeIsNeverQuiet:
    """A merge the policy allowed on a probable pair shows as probable, with its score."""

    def _weak_pair(self) -> list[EntityRecord]:
        """The same name, half the address, a different phone: probable, not confirmed."""
        return [
            _excel(record_id="excel", tax=""),
            _database(record_id="database", tax="", address="15 شارع الجلاء الجيزة", phone="0111"),
        ]

    def test_the_pair_is_probable_and_is_not_merged_by_default(self) -> None:
        """The pair is probable and is not merged by default."""
        reconciliation = MatchEngine().reconcile(self._weak_pair())
        assert [result.decision for result in reconciliation.results] == [Decision.PROBABLE]
        assert reconciliation.entities == 2
        assert len(reconciliation.review_queue()) == 1

    def test_a_policy_that_merges_probable_keeps_the_degree(self) -> None:
        """A policy that merges probable keeps the degree."""
        engine = MatchEngine(MatchPolicy(merge_probable=True))
        reconciliation = engine.reconcile(self._weak_pair())
        assert reconciliation.entities == 1
        entity = reconciliation.entity_details[0]
        assert entity.bindings[0].decision == Decision.PROBABLE.value
        assert entity.bindings[0].confidence < engine.policy.confirm_threshold
        assert entity.confidence == entity.bindings[0].confidence
        assert entity.needs_review is True

    def test_the_log_still_says_probable_with_its_score(self) -> None:
        """The log still says probable with its score."""
        engine = MatchEngine(MatchPolicy(merge_probable=True))
        reconciliation = engine.reconcile(self._weak_pair())
        log = DecisionLog.from_reconciliation(
            reconciliation, created_at="2026-12-10T12:00:00+00:00"
        )
        payload = log.to_dict()
        assert payload["counts"]["probable"] == 1
        assert payload["decisions"][0]["confidence"] < engine.policy.confirm_threshold


class TestAnEntityUnderReview:
    """An entity a refused merge touches is marked, so a report can hold it back."""

    def test_both_sides_of_a_refused_merge_are_marked_for_review(self) -> None:
        """Both sides of a refused merge are marked for review."""
        records = [
            _excel(record_id="A", tax="111111111"),
            _pdf(record_id="B"),
            _database(record_id="C", tax="222222222"),
        ]
        reconciliation = MatchEngine().reconcile(records)
        assert len(reconciliation.entity_details) == 2
        assert all(entity.needs_review for entity in reconciliation.entity_details)
        assert any(entity.bindings for entity in reconciliation.entity_details)

    def test_the_clean_entity_of_a_quiet_run_is_not_marked(self) -> None:
        """The clean entity of a quiet run is not marked."""
        reconciliation = MatchEngine().reconcile([_excel(), _database()])
        assert reconciliation.entity_details[0].needs_review is False
