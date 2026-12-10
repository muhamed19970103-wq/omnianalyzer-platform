"""The decision ledger: no value changes without a record, and the record chains."""

from __future__ import annotations

from pathlib import Path

import pytest

from omni.normalization.pipeline import FieldPolicy, normalize_field
from omni.validation.findings import finding, report
from omni.validation.ledger import GENESIS, DecisionLedger, LedgerEntry


def _ledger() -> DecisionLedger:
    ledger = DecisionLedger(actor="test")
    ledger.record(
        kind="normalize",
        subject="amount",
        before="1,234.56",
        after="1234.56",
        reason_ar="فصل الآلاف عن العلامة العشرية",
        source="normalization policy: money",
        rule_id="N-NUM-01",
    )
    return ledger


class TestTheChain:
    """Each entry hashes the one before it, so an edited entry stops verifying."""

    def test_the_first_entry_starts_from_the_genesis_hash(self) -> None:
        """The chain has one beginning, and it is declared."""
        assert _ledger().entries[0].prev_hash == GENESIS

    def test_every_entry_is_chained_to_the_one_before_it(self) -> None:
        """An entry carries the hash of its predecessor, so order is provable."""
        ledger = _ledger()
        ledger.record(
            kind="accept",
            subject="amount",
            before="1234.56",
            after="1234.56",
            reason_ar="قيمة مقبولة",
            source="validation",
        )
        assert ledger.entries[1].prev_hash == ledger.entries[0].hash

    def test_the_chain_verifies(self) -> None:
        """A ledger nobody touched verifies."""
        assert _ledger().verify()

    def test_editing_an_entry_breaks_the_chain(self) -> None:
        """Rewriting history is the thing this exists to prevent."""
        ledger = _ledger()
        entry = ledger.entries[0]
        tampered = LedgerEntry(**{**entry.to_dict(), "after": "9999.99"})
        object.__setattr__(ledger, "_entries", [tampered])
        assert not ledger.verify()

    def test_dropping_the_first_entry_breaks_the_chain(self) -> None:
        """Removing an entry from the middle leaves a predecessor nobody produced."""
        ledger = _ledger()
        ledger.record(
            kind="reject",
            subject="amount",
            before="abc",
            after="",
            reason_ar="غير مقروء",
            source="validation",
        )
        object.__setattr__(ledger, "_entries", [ledger.entries[1]])
        assert not ledger.verify()

    def test_dropping_the_last_entry_is_not_visible_to_the_chain_alone(self) -> None:
        """A documented limit: the chain proves order and content, not completeness.

        Removing the newest entries leaves a chain that still verifies, so the
        ledger's entry count has to be anchored elsewhere (the report that quotes
        it, and the count in the delivery record). Stated here so nobody reads
        the chain as proof that nothing was cut off the end.
        """
        ledger = _ledger()
        ledger.record(
            kind="reject",
            subject="amount",
            before="abc",
            after="",
            reason_ar="غير مقروء",
            source="validation",
        )
        object.__setattr__(ledger, "_entries", [ledger.entries[0]])
        assert ledger.verify()


class TestWhatIsRecorded:
    """A normalization, a finding and a report are recorded with their reason and source."""

    def test_a_normalization_is_recorded_with_its_rule_and_reason(self) -> None:
        """The field, the rule, the two values and the Arabic reason."""
        ledger = DecisionLedger()
        field = normalize_field("name", "السيد أحمد", FieldPolicy(kind="name"))
        entry = ledger.record_normalization(field)
        assert entry.subject == "name"
        assert entry.before == "السيد أحمد"
        assert entry.after == "احمد"
        assert entry.rule_id
        assert entry.reason_ar

    def test_a_refusal_is_recorded_as_a_rejection(self) -> None:
        """A value the platform could not read is a decision too."""
        ledger = DecisionLedger()
        field = normalize_field("amount", "غير متاح", FieldPolicy(kind="number"))
        entry = ledger.record_normalization(field)
        assert entry.kind == "reject"
        assert entry.code == "OMNI-NRM-010"

    def test_a_finding_is_recorded_with_its_code(self) -> None:
        """Every finding the report shows is also in the trail."""
        ledger = DecisionLedger()
        ledger.record_report(report("invoice", finding("OMNI-VAL-020", subject="a", detail="x")))
        assert ledger.entries[0].kind == "finding"
        assert ledger.entries[0].code == "OMNI-VAL-020"

    def test_the_subject_index_answers_why_this_value_changed(self) -> None:
        """A user asks about one field and gets that field's decisions."""
        ledger = _ledger()
        ledger.record(
            kind="accept",
            subject="other",
            before="1",
            after="1",
            reason_ar="مقبول",
            source="validation",
        )
        assert len(ledger.for_subject("amount")) == 1

    def test_an_unknown_kind_is_refused(self) -> None:
        """A decision that is not one of the declared kinds is a bug."""
        with pytest.raises(ValueError, match="unknown ledger kind"):
            DecisionLedger().record(
                kind="guess",
                subject="x",
                before="1",
                after="2",
                reason_ar="",
                source="",
            )


class TestPersistence:
    """The ledger round-trips through JSONL and still verifies after a reload."""

    def test_the_ledger_round_trips_through_jsonl(self, tmp_path: Path) -> None:
        """The trail survives the process, and still verifies after a reload."""
        ledger = _ledger()
        path = ledger.to_jsonl(tmp_path / "ledger.jsonl")
        restored = DecisionLedger.from_jsonl(path)
        assert len(restored) == 1
        assert restored.verify()
        assert restored.entries[0].hash == ledger.entries[0].hash

    def test_a_reloaded_ledger_notices_an_edit_on_disk(self, tmp_path: Path) -> None:
        """A hand-edited file does not verify, which is the point of the chain."""
        ledger = _ledger()
        path = ledger.to_jsonl(tmp_path / "ledger.jsonl")
        text = path.read_text(encoding="utf-8")
        path.write_text(text.replace("1234.56", "9999.99"), encoding="utf-8")
        assert not DecisionLedger.from_jsonl(path).verify()
