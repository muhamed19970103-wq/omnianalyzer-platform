"""One entity seen through three sources, and the merges that must not happen.

The four outcomes the item asks for - a confirmed match, a probable one, a conflict
and no match - are pinned in ``test_cross_source_matching.py``. This file pins the
thing that file cannot see: what a *set* of decisions does when the pairs agree with
each other and the entity they would build contradicts itself.

The load-bearing case is ``TestAHardIdentifierIsAnInvariant``: A carries tax number
111, B carries no tax number, C carries 222, and B agrees with both. Merging all
three would put one entity in the ledger holding two tax numbers, and an accountant
could build a return on it. The engine must produce at least two entities, must never
produce one entity holding both numbers, and must write the refusal down with both
values and a reason a person can read.
"""

from __future__ import annotations

import itertools
from dataclasses import replace

from omni.analysis.cross_source import (
    Decision,
    DecisionLog,
    EntityRecord,
    MatchEngine,
    from_database_row,
    from_excel_row,
    from_pdf_text,
)
from omni.analysis.cross_source.entities import build_entities

_TAX_ONE = "111111111"
_TAX_TWO = "222222222"
_NAME = "شركة النور للتجارة"
_ADDRESS = "15 شارع الجلاء، القاهرة"
_PHONE = "0100 123 4567"


def _excel(tax: str = _TAX_ONE, name: str = _NAME, record_id: str = "excel") -> EntityRecord:
    """One sighting as a worksheet row."""
    record, _report = from_excel_row(
        {
            "اسم الشركة": name,
            "الرقم الضريبي": "-".join((tax[0:3], tax[3:6], tax[6:9])) if tax else "",
            "العنوان": _ADDRESS,
            "الهاتف": _PHONE,
        },
        sheet="العملاء",
        row_number=14,
        uri="clients.xlsx",
        record_id=record_id,
    )
    return record


def _pdf(tax: str = _TAX_ONE, name: str = _NAME, record_id: str = "pdf") -> EntityRecord:
    """The same sighting as the text a scanned invoice produced."""
    lines = [f"اسم الشركة: {name}"]
    if tax:
        lines.append(f"الرقم الضريبي: {tax}")
    lines.append(f"العنوان: {_ADDRESS}")
    lines.append(f"الهاتف: +20 {_PHONE[1:]}")
    record, _report = from_pdf_text(
        "\n".join(lines), uri="invoices.pdf", page="3", record_id=record_id
    )
    return record


def _database(tax: str = _TAX_ONE, name: str = _NAME, record_id: str = "database") -> EntityRecord:
    """The same sighting as a row an ERP cursor returned."""
    row: dict[str, object] = {
        "company": name,
        "address": _ADDRESS,
        "phone": _PHONE,
    }
    if tax:
        row["tax_id"] = tax
    record, _report = from_database_row(
        row, uri="db://erp", table="customers", key="88", record_id=record_id
    )
    return record


def _tax_values(record: EntityRecord) -> set[str]:
    """Every tax number one record prints, as the key it compares on."""
    return {item.key for item in record.identifiers if item.kind.value == "tax_id"}


class TestOneEntityThroughThreeSources:
    """Excel, a PDF and a database row that describe one customer are one entity."""

    def test_three_sources_become_one_entity(self) -> None:
        """Three sources become one entity."""
        records = [_excel(), _pdf(), _database()]
        reconciliation = MatchEngine().reconcile(records)
        assert reconciliation.entities == 1
        assert reconciliation.clusters == (("database", "excel", "pdf"),)
        assert reconciliation.refusals == ()

    def test_every_pair_of_the_three_is_confirmed(self) -> None:
        """Every pair of the three is confirmed."""
        reconciliation = MatchEngine().reconcile([_excel(), _pdf(), _database()])
        assert {result.decision for result in reconciliation.results} == {Decision.CONFIRMED}


class TestAHardIdentifierIsAnInvariant:
    """One entity holds one value per hard identifier kind, whatever the pairs say."""

    def _bridge(self) -> list[EntityRecord]:
        """A tax 111, C tax 222, and B in the middle carrying neither."""
        return [
            _excel(_TAX_ONE, record_id="A"),
            _pdf("", record_id="B"),
            _database(_TAX_TWO, record_id="C"),
        ]

    def test_a_bridge_record_cannot_merge_two_tax_numbers(self) -> None:
        """A bridge record cannot merge two tax numbers."""
        reconciliation = MatchEngine().reconcile(self._bridge())
        assert reconciliation.entities >= 2
        assert ("A", "B", "C") not in reconciliation.clusters

    def test_no_entity_ever_holds_two_tax_numbers(self) -> None:
        """No entity ever holds two tax numbers."""
        records = self._bridge()
        reconciliation = MatchEngine().reconcile(records)
        by_id = {record.record_id: record for record in records}
        for cluster in reconciliation.clusters:
            printed: set[str] = set()
            for record_id in cluster:
                printed |= _tax_values(by_id[record_id])
            assert len(printed) <= 1, f"entity {cluster} holds {sorted(printed)}"

    def test_every_record_lands_in_exactly_one_entity(self) -> None:
        """Every record lands in exactly one entity."""
        reconciliation = MatchEngine().reconcile(self._bridge())
        placed = [record_id for cluster in reconciliation.clusters for record_id in cluster]
        assert sorted(placed) == ["A", "B", "C"]

    def test_the_refused_merge_is_written_with_both_values(self) -> None:
        """The refused merge is written with both values."""
        reconciliation = MatchEngine().reconcile(self._bridge())
        assert len(reconciliation.refusals) == 1
        refusal = reconciliation.refusals[0]
        assert refusal.kind.value == "tax_id"
        assert set(refusal.left_values) | set(refusal.right_values) == {_TAX_ONE, _TAX_TWO}
        assert _TAX_ONE in refusal.reason
        assert _TAX_TWO in refusal.reason

    def test_the_refusal_carries_a_reason_a_person_can_read(self) -> None:
        """The refusal carries a reason a person can read."""
        refusal = MatchEngine().reconcile(self._bridge()).refusals[0]
        assert "tax_id" in refusal.reason
        assert refusal.reason_ar
        assert "الرقم الضريبي" in refusal.reason_ar

    def test_the_order_the_sources_were_read_in_does_not_change_the_entities(self) -> None:
        """The order the sources were read in does not change the entities."""
        expected: set[frozenset[str]] | None = None
        for order in itertools.permutations(self._bridge()):
            reconciliation = MatchEngine().reconcile(list(order))
            found = {frozenset(cluster) for cluster in reconciliation.clusters}
            if expected is None:
                expected = found
            assert found == expected

    def test_the_same_conflict_twice_is_still_one_entity_each_side(self) -> None:
        """The same conflict twice is still one entity each side."""
        records = [
            *self._bridge(),
            _excel(_TAX_ONE, record_id="A2"),
            _database(_TAX_TWO, record_id="C2"),
        ]
        reconciliation = MatchEngine().reconcile(records)
        by_id = {record.record_id: record for record in records}
        for cluster in reconciliation.clusters:
            printed = {key for record_id in cluster for key in _tax_values(by_id[record_id])}
            assert len(printed) <= 1


class TestAnIdentifierIsASet:
    """A record may print more than one value of a kind, and one shared value is enough."""

    def _two_values(self) -> tuple[EntityRecord, EntityRecord]:
        record, _report = from_excel_row(
            {"اسم الشركة": "شركة النور القابضة", "الرقم الضريبي": "111111111"},
            sheet="العملاء",
            row_number=2,
            uri="holding.xlsx",
            record_id="holding",
        )
        second, _second = from_excel_row(
            {"اسم الشركة": "شركة النور القابضة - فرع", "الرقم الضريبي": "222222222"},
            sheet="العملاء",
            row_number=3,
            uri="holding.xlsx",
            record_id="branch",
        )
        return record, second

    def test_a_shared_value_among_many_is_a_match(self) -> None:
        """A shared value among many is a match."""
        first, second = self._two_values()
        holding = replace(first, identifiers=(*first.identifiers, *second.identifiers))
        shared = replace(second, record_id="branch-again")
        decision = MatchEngine().compare(holding, shared)
        assert decision.decision is Decision.CONFIRMED
        assert decision.rule == "identifier.tax_id.equal"

    def test_two_records_with_one_shared_value_are_one_entity(self) -> None:
        """Two records with one shared value are one entity."""
        first, second = self._two_values()
        holding = replace(first, identifiers=(*first.identifiers, *second.identifiers))
        reconciliation = MatchEngine().reconcile([holding, replace(second, record_id="again")])
        assert reconciliation.entities == 1


class TestContradictingIdentifiers:
    """One number matching while another differs is contradictory data, not a merge."""

    def test_a_matching_registry_with_two_tax_numbers_is_a_conflict(self) -> None:
        """A matching registry with two tax numbers is a conflict."""
        left, _left_report = from_excel_row(
            {
                "اسم الشركة": _NAME,
                "الرقم الضريبي": _TAX_ONE,
                "السجل التجاري": "555",
                "العنوان": _ADDRESS,
            },
            sheet="العملاء",
            row_number=4,
            uri="clients.xlsx",
            record_id="left",
        )
        right, _right_report = from_database_row(
            {
                "company": _NAME,
                "tax_id": _TAX_TWO,
                "commercial_registry": "555",
                "address": _ADDRESS,
            },
            uri="db://erp",
            table="customers",
            key="7",
            record_id="right",
        )
        decision = MatchEngine().compare(left, right)
        assert decision.decision is Decision.CONFLICT
        assert decision.rule == "identifier.contradiction"
        assert "contradicts" in " ".join(decision.notes)
        assert decision.rule_label_ar


class TestTheLogCarriesTheRefusal:
    """A refused merge is part of the record, not a line in a log file nobody reads."""

    def test_the_decision_log_holds_the_refused_merges(self) -> None:
        """The decision log holds the refused merges."""
        reconciliation = MatchEngine().reconcile(
            [
                _excel(_TAX_ONE, record_id="A"),
                _pdf("", record_id="B"),
                _database(_TAX_TWO, record_id="C"),
            ]
        )
        log = DecisionLog.from_reconciliation(
            reconciliation, created_at="2026-12-10T12:00:00+00:00"
        )
        payload = log.to_dict()
        assert payload["refused_merge_count"] == 1
        refused = payload["refused_merges"][0]
        assert refused["kind"] == "tax_id"
        assert refused["reason"]
        assert refused["reason_ar"]

    def test_the_json_view_carries_the_refusal_in_arabic(self) -> None:
        """The json view carries the refusal in arabic."""
        reconciliation = MatchEngine().reconcile(
            [
                _excel(_TAX_ONE, record_id="A"),
                _pdf("", record_id="B"),
                _database(_TAX_TWO, record_id="C"),
            ]
        )
        log = DecisionLog.from_reconciliation(
            reconciliation, created_at="2026-12-10T12:00:00+00:00"
        )
        assert "reason_ar" in log.to_json()


class TestBuildEntitiesRefusesWithoutTheEngine:
    """The invariant is a property of grouping, so it holds for any caller of it."""

    def test_grouping_a_confirmed_chain_refuses_the_contradiction(self) -> None:
        """Grouping a confirmed chain refuses the contradiction."""
        records = [
            _excel(_TAX_ONE, record_id="A"),
            _pdf("", record_id="B"),
            _database(_TAX_TWO, record_id="C"),
        ]
        engine = MatchEngine()
        reconciliation = engine.reconcile(records)
        clusters, refusals = build_entities(records, reconciliation.results, engine.policy)
        assert len(clusters) >= 2
        assert refusals == reconciliation.refusals
