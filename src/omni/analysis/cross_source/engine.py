"""Comparing records and reconciling a whole set, with the decision written down.

The engine answers one question per pair - same entity, different entity, or not
enough evidence - and one question per set: which sightings belong together.

The order of the decision is the part that matters:

1. **A hard identifier that differs ends the comparison.** Two records with
   different tax numbers are two entities, whatever their names say. When they
   otherwise look like the same entity - some field at or above the corroborating
   level - the decision is ``conflict`` and a person should see it; when nothing
   else agrees they are simply two records, and the decision is ``none``. Either
   way nothing merges, and the confidence of a conflict is 1.0: the number means
   "certain of the decision", not "certain they match".
2. **A hard identifier that matches ends the comparison the other way.** One tax
   number is one legal entity, so the decision is ``confirmed`` even when the
   names were typed differently in the two systems.
3. **Otherwise the weighted score decides, and a single field cannot confirm.**
   A name alone, however identical, reaches ``probable`` and waits for a second
   field to agree; ``confirmed`` needs two fields at or above the corroborating
   score. A record that agrees on one field only is a question for a person, not
   a merge.
4. **A tie is not a match.** When two candidates score within the tie margin of
   each other, both are marked ambiguous and a confirmed pair is pulled back to
   ``probable``. Two possible answers are not one answer.
5. **A set of confirmed pairs can still contradict itself.** A and B agree, B and C
   agree, and A and C carry two different tax numbers. Merging all three would put
   one entity in the ledger holding two tax numbers while the same run's log says A
   and C are two entities, so that merge is refused and written down with both
   values: :mod:`omni.analysis.cross_source.entities` owns that level.

Blocking comes first, because comparing every record against every record is
quadratic: records are bucketed on their identifiers, their name tokens and the
last digits of their phone, and only records sharing a bucket are compared. A
bucket larger than the policy allows is split on a second key and counted, so a
missed link can be traced to the blocking rather than to the scoring.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from decimal import Decimal
from enum import StrEnum
from itertools import combinations
from typing import Final

from omni.analysis.cross_source.entities import (
    Entity,
    RefusedMerge,
    assemble,
    build_entities,
)
from omni.analysis.cross_source.keys import name_tokens
from omni.analysis.cross_source.records import EntityRecord
from omni.analysis.cross_source.rules import RULE_LABELS_AR, Evidence, compare_records
from omni.core.exceptions import OmniValueError
from omni.core.ids import canonical_json, sha256_hex

#: What each field is worth when the score is an average. The numbers are a
#: statement about evidence, not about importance: a name is what two systems are
#: most likely to share, and a phone number is shared by an office and a household.
DEFAULT_WEIGHTS: Final[dict[str, float]] = {
    "name": 0.55,
    "address": 0.20,
    "phone": 0.10,
    "amount": 0.10,
    "account_no": 0.10,
    "customer_no": 0.05,
    "email": 0.05,
}

#: Digits of a phone number that block two records together.
_BLOCK_PHONE_DIGITS: Final[int] = 7
#: A block needs at least this many members to produce a pair.
_MIN_BLOCKS: Final[int] = 2
#: A name token shared by more than this share of the records says nothing about
#: which record it is: «تجارة» is on half the register. It stops blocking there.
_MAX_TOKEN_SHARE: Final[float] = 0.25
#: The share rule only applies once the set is big enough for a frequency to mean
#: anything; below this many records every token keeps blocking.
_MIN_TOKEN_RECORDS: Final[int] = 25
#: Keys that are unique by nature and always block, however common the field is.
_ALWAYS_SELECTIVE: Final[tuple[str, ...]] = ("id:", "phone:")
#: Two scores that differ only by the last bit of a float are one score.
_FLOAT_EPSILON: Final[float] = 1e-9
#: One agreeing field is a question; this many is corroboration.
_MIN_CORROBORATING_FIELDS: Final[int] = 2


class Decision(StrEnum):
    """What the engine concluded about one pair."""

    CONFIRMED = "confirmed"
    PROBABLE = "probable"
    CONFLICT = "conflict"
    NONE = "none"


#: The word the interface shows for each decision, in the product's language.
DECISION_LABELS_AR: Final[dict[Decision, str]] = {
    Decision.CONFIRMED: "نفس الكيان",
    Decision.PROBABLE: "مرجّح — يحتاج مراجعة",
    Decision.CONFLICT: "كيانان مختلفان",
    Decision.NONE: "لا تطابق",
}


@dataclass(frozen=True, slots=True)
class MatchPolicy:
    """How much each field counts and where the decision boundaries sit."""

    weights: Mapping[str, float] = field(default_factory=lambda: dict(DEFAULT_WEIGHTS))
    confirm_threshold: float = 0.90
    probable_threshold: float = 0.75
    corroborating_score: float = 0.85
    tie_margin: float = 0.02
    resemblance_floor: float = 0.85
    amount_tolerance: Decimal = Decimal("0.01")
    max_block_size: int = 500
    cross_source_only: bool = False
    merge_probable: bool = False

    def __post_init__(self) -> None:
        """Refuse a policy whose thresholds would make the decision meaningless."""
        object.__setattr__(
            self, "weights", {str(key): float(value) for key, value in self.weights.items()}
        )
        for name in (
            "confirm_threshold",
            "probable_threshold",
            "corroborating_score",
            "resemblance_floor",
        ):
            value = getattr(self, name)
            if not 0.0 <= value <= 1.0:
                raise OmniValueError(
                    f"{name} must be between 0 and 1",
                    code="OMNI-XSRC-020",
                    context={name: value},
                )
        if self.probable_threshold > self.confirm_threshold:
            raise OmniValueError(
                "probable_threshold cannot be above confirm_threshold",
                code="OMNI-XSRC-021",
                context={
                    "probable_threshold": self.probable_threshold,
                    "confirm_threshold": self.confirm_threshold,
                },
            )
        if not isinstance(self.amount_tolerance, Decimal):
            raise OmniValueError(
                "amount_tolerance must be a Decimal",
                code="OMNI-XSRC-022",
                context={"type": type(self.amount_tolerance).__name__},
            )
        if self.max_block_size < _MIN_BLOCKS:
            raise OmniValueError(
                "max_block_size must be at least 2",
                code="OMNI-XSRC-023",
                context={"max_block_size": self.max_block_size},
            )

    def weight(self, field_name: str) -> float:
        """How much ``field_name`` counts in the weighted score."""
        return self.weights.get(field_name, 0.0)

    def to_dict(self) -> dict[str, object]:
        """A JSON-ready view, stable enough to hash."""
        return {
            "weights": dict(sorted(self.weights.items())),
            "confirm_threshold": self.confirm_threshold,
            "probable_threshold": self.probable_threshold,
            "corroborating_score": self.corroborating_score,
            "resemblance_floor": self.resemblance_floor,
            "tie_margin": self.tie_margin,
            "amount_tolerance": format(self.amount_tolerance, "f"),
            "max_block_size": self.max_block_size,
            "cross_source_only": self.cross_source_only,
            "merge_probable": self.merge_probable,
        }

    def fingerprint(self) -> str:
        """A digest of the policy, so a log can be tied to the rules that made it."""
        return sha256_hex(canonical_json(self.to_dict()))


@dataclass(frozen=True, slots=True)
class MatchResult:
    """One pair, one decision, and everything that led to it."""

    left_id: str
    right_id: str
    decision: Decision
    confidence: float
    field_score: float
    rule: str
    evidence: tuple[Evidence, ...] = ()
    ambiguous: bool = False
    source_pair: str = ""
    notes: tuple[str, ...] = ()

    @property
    def label_ar(self) -> str:
        """The decision in the product's language."""
        return DECISION_LABELS_AR[self.decision]

    @property
    def rule_label_ar(self) -> str:
        """The decisive rule in the product's language."""
        return RULE_LABELS_AR.get(self.rule, self.rule)

    @property
    def pair(self) -> tuple[str, str]:
        """The two record ids, in the order they were compared."""
        return (self.left_id, self.right_id)

    @property
    def comparable_fields(self) -> int:
        """How many fields carried a weight, which is how many were compared."""
        return sum(1 for item in self.evidence if item.weight > 0)

    def explain(self) -> str:
        """One sentence a reviewer can read without opening the evidence."""
        parts = [
            f"{self.left_id} -> {self.right_id}",
            f"{self.decision.value} (confidence {self.confidence:.3f})",
            f"rule {self.rule} [{self.rule_label_ar}]",
            f"field score {self.field_score:.3f} over {self.comparable_fields} field(s)",
        ]
        if self.ambiguous:
            parts.append("ambiguous: another candidate scored within the tie margin")
        parts.extend(self.notes)
        return "; ".join(parts)

    def to_dict(self) -> dict[str, object]:
        """A JSON-ready view of the whole decision."""
        return {
            "left_id": self.left_id,
            "right_id": self.right_id,
            "decision": self.decision.value,
            "label_ar": self.label_ar,
            "confidence": round(self.confidence, 6),
            "field_score": round(self.field_score, 6),
            "rule": self.rule,
            "rule_label_ar": self.rule_label_ar,
            "ambiguous": self.ambiguous,
            "source_pair": self.source_pair,
            "notes": list(self.notes),
            "evidence": [item.to_dict() for item in self.evidence],
        }


@dataclass(frozen=True, slots=True)
class Reconciliation:
    """Every decision over a set of records, and the entities they form."""

    policy: MatchPolicy
    records: int
    candidate_pairs: int
    blocks: int
    oversized_blocks: int
    unblocked_records: int
    results: tuple[MatchResult, ...] = ()
    clusters: tuple[tuple[str, ...], ...] = ()
    refusals: tuple[RefusedMerge, ...] = ()
    entity_details: tuple[Entity, ...] = ()

    @property
    def counts(self) -> dict[str, int]:
        """How many pairs reached each decision."""
        counts = {decision.value: 0 for decision in Decision}
        for result in self.results:
            counts[result.decision.value] += 1
        return counts

    @property
    def entities(self) -> int:
        """How many distinct entities the records resolve to."""
        return len(self.clusters)

    def review_queue(self) -> tuple[MatchResult, ...]:
        """The pairs a person must look at: probable and ambiguous ones."""
        return tuple(
            result
            for result in self.results
            if result.decision is Decision.PROBABLE or result.ambiguous
        )

    def entity_of(self, record_id: str) -> tuple[str, ...]:
        """The cluster ``record_id`` belongs to, or just itself."""
        for cluster in self.clusters:
            if record_id in cluster:
                return cluster
        return (record_id,)

    def entity_detail(self, record_id: str) -> Entity | None:
        """The entity ``record_id`` belongs to, with its provenance, or None."""
        for entity in self.entity_details:
            if record_id in entity.record_ids:
                return entity
        return None

    def to_dict(self) -> dict[str, object]:
        """A JSON-ready view of the whole reconciliation."""
        return {
            "policy": self.policy.to_dict(),
            "policy_fingerprint": self.policy.fingerprint(),
            "records": self.records,
            "candidate_pairs": self.candidate_pairs,
            "blocks": self.blocks,
            "oversized_blocks": self.oversized_blocks,
            "unblocked_records": self.unblocked_records,
            "entities": self.entities,
            "counts": self.counts,
            "clusters": [list(cluster) for cluster in self.clusters],
            "refused_merges": [refusal.to_dict() for refusal in self.refusals],
            "refused_merge_count": len(self.refusals),
            "entity_details": [entity.to_dict() for entity in self.entity_details],
            "decisions": [result.to_dict() for result in self.results],
        }

    def explain(self) -> tuple[str, ...]:
        """One line per decision, plus the counts behind them."""
        counts = self.counts
        header = (
            f"{self.records} record(s), {self.candidate_pairs} pair(s) compared in "
            f"{self.blocks} block(s): {counts[Decision.CONFIRMED.value]} confirmed, "
            f"{counts[Decision.PROBABLE.value]} probable, "
            f"{counts[Decision.CONFLICT.value]} conflicting, "
            f"{counts[Decision.NONE.value]} no match; {self.entities} entit(ies), "
            f"{len(self.refusals)} merge(s) refused"
        )
        return (
            header,
            *(result.explain() for result in self.results),
            *(refusal.reason for refusal in self.refusals),
        )


class MatchEngine:
    """Compares two records, or reconciles a set of them under one policy."""

    def __init__(self, policy: MatchPolicy | None = None) -> None:
        """Build the engine on a policy, or on the defaults."""
        self._policy = policy or MatchPolicy()

    @property
    def policy(self) -> MatchPolicy:
        """The policy every decision in this engine is made under."""
        return self._policy

    # ---- one pair ------------------------------------------------------
    def compare(self, left: EntityRecord, right: EntityRecord) -> MatchResult:
        """Decide one pair, and record every comparison behind the decision."""
        evidence = compare_records(
            left,
            right,
            weights=self._policy.weights,
            amount_tolerance=self._policy.amount_tolerance,
        )
        field_score = self._field_score(evidence)
        decision, confidence, rule, notes = self._decide(evidence, field_score)
        return MatchResult(
            left_id=left.record_id,
            right_id=right.record_id,
            decision=decision,
            confidence=confidence,
            field_score=field_score,
            rule=rule,
            evidence=evidence,
            source_pair=f"{left.source.kind.value}->{right.source.kind.value}",
            notes=notes,
        )

    def _field_score(self, evidence: Sequence[Evidence]) -> float:
        """The weighted average over the fields that could actually be compared."""
        comparable = [item for item in evidence if item.weight > 0]
        if not comparable:
            return 0.0
        total = sum(item.weight for item in comparable)
        return sum(item.contribution for item in comparable) / total

    def _on_identifier(
        self, evidence: Sequence[Evidence]
    ) -> tuple[Decision, float, str, tuple[str, ...]] | None:
        """Settle a pair the hard identifiers alone can settle, or return None."""
        conflicts = [item for item in evidence if item.hard and item.score == 0.0]
        matches = [item for item in evidence if item.hard and item.score == 1.0]
        if conflicts and matches:
            first, other = conflicts[0], matches[0]
            return (
                Decision.CONFLICT,
                1.0,
                "identifier.contradiction",
                (
                    f"{first.field} is {first.left_key!r} in one source and "
                    f"{first.right_key!r} in the other, while {other.field} matches "
                    f"({other.left_key!r}); the data contradicts itself, so a person has "
                    f"to say which number is right before anything merges",
                ),
            )
        if conflicts:
            first = conflicts[0]
            resemblance = max((item.score for item in evidence if item.weight > 0), default=0.0)
            if resemblance < self._policy.resemblance_floor:
                return (
                    Decision.NONE,
                    0.0,
                    f"identifier.{first.field}.differs",
                    (
                        "the identifiers differ and nothing else about the two records "
                        "agrees, so they are two unrelated records rather than a conflict",
                    ),
                )
            return (
                Decision.CONFLICT,
                1.0,
                first.rule,
                (
                    f"{first.field} is {first.left_key!r} in one source and "
                    f"{first.right_key!r} in the other, while the records look alike; "
                    f"the number is issued once per legal entity, so these are two entities",
                ),
            )
        if not matches:
            return None
        first = matches[0]
        notes = [f"{first.field} matches on both sides, and it is issued once per entity"]
        disagreeing = [
            item.field
            for item in evidence
            if item.weight > 0 and item.score < self._policy.corroborating_score
        ]
        if disagreeing:
            notes.append(
                "the identifier decided against the fields that disagree: " + ", ".join(disagreeing)
            )
        return Decision.CONFIRMED, 1.0, first.rule, tuple(notes)

    def _decide(
        self, evidence: Sequence[Evidence], field_score: float
    ) -> tuple[Decision, float, str, tuple[str, ...]]:
        """Apply the four steps of the decision order."""
        settled = self._on_identifier(evidence)
        if settled is not None:
            return settled
        agreeing = [
            item
            for item in evidence
            if item.weight > 0 and item.score >= self._policy.corroborating_score
        ]
        weighted = [item for item in evidence if item.weight > 0]
        best = max(weighted, key=lambda item: item.contribution, default=None)
        rule = best.rule if best is not None else "none.comparable"
        if not weighted:
            return (
                Decision.NONE,
                0.0,
                rule,
                ("no field is present on both sides, so nothing could be compared",),
            )
        if (
            field_score >= self._policy.confirm_threshold
            and len(agreeing) >= _MIN_CORROBORATING_FIELDS
        ):
            return (
                Decision.CONFIRMED,
                field_score,
                rule,
                (f"{len(agreeing)} fields agree at or above {self._policy.corroborating_score}",),
            )
        if field_score >= self._policy.probable_threshold:
            notes = [f"{len(agreeing)} field(s) agree, which is not enough to confirm on its own"]
            return Decision.PROBABLE, field_score, rule, tuple(notes)
        threshold = self._policy.probable_threshold
        return (
            Decision.NONE,
            field_score,
            rule,
            (f"the weighted score is below the probable threshold {threshold}",),
        )

    # ---- a set of records ----------------------------------------------
    def reconcile(self, records: Iterable[EntityRecord]) -> Reconciliation:
        """Compare every candidate pair in ``records`` and group the matches."""
        items = tuple(records)
        seen: set[str] = set()
        for record in items:
            if record.record_id in seen:
                raise OmniValueError(
                    f"two records share the id {record.record_id!r}; the log could not "
                    f"tell their decisions apart",
                    code="OMNI-XSRC-024",
                    context={"record_id": record.record_id},
                )
            seen.add(record.record_id)
        pairs, blocks, oversized, unblocked = self._candidate_pairs(items)
        results: list[MatchResult] = []
        for left_index, right_index in sorted(pairs):
            left, right = items[left_index], items[right_index]
            if self._policy.cross_source_only and left.source.kind is right.source.kind:
                continue
            results.append(self.compare(left, right))
        clusters, _ = build_entities(items, results, self._policy)
        decided = self._mark_ambiguity(results, clusters)
        clusters, refusals = build_entities(items, decided, self._policy)
        return Reconciliation(
            policy=self._policy,
            records=len(items),
            candidate_pairs=len(results),
            blocks=blocks,
            oversized_blocks=oversized,
            unblocked_records=unblocked,
            results=decided,
            clusters=clusters,
            refusals=refusals,
            entity_details=assemble(items, decided, clusters, refusals),
        )

    def _block_keys(self, record: EntityRecord) -> set[str]:
        """The keys that put a record in a bucket with its possible twins."""
        keys: set[str] = set()
        for identifier in record.identifiers:
            keys.add(f"id:{identifier.kind.value}:{identifier.key}")
        for name in record.names:
            for token in name_tokens(name):
                keys.add(f"name:{token}")
        if len(record.phone_key) >= _BLOCK_PHONE_DIGITS:
            keys.add(f"phone:{record.phone_key[-_BLOCK_PHONE_DIGITS:]}")
        return keys

    def _candidate_pairs(
        self, records: Sequence[EntityRecord]
    ) -> tuple[set[tuple[int, int]], int, int, int]:
        """The pairs worth comparing, and the blocking facts behind them.

        A token carried by more than a quarter of the records cannot narrow anything
        down, so it stops being a blocking key once the set is large enough for
        that share to mean something; the identifiers and the phone digits always
        block, because they are unique by nature. The share is read against the
        block limit too, so a token that would build a bucket too large to compare
        stops blocking before it builds one. A bucket still larger than the
        policy allows is skipped and counted rather than compared: a quadratic
        block costs more than the link it might find, and the count is how the log
        says a link could have been missed.
        """
        per_record = [self._block_keys(record) for record in records]
        frequency: dict[str, int] = defaultdict(int)
        for keys in per_record:
            for key in keys:
                frequency[key] += 1
        share_limit = max(
            _MIN_TOKEN_RECORDS,
            min(self._policy.max_block_size, int(len(records) * _MAX_TOKEN_SHARE)),
        )
        buckets: dict[str, list[int]] = defaultdict(list)
        unblocked = 0
        for index, keys in enumerate(per_record):
            selective = {
                key
                for key in keys
                if key.startswith(_ALWAYS_SELECTIVE) or frequency[key] <= share_limit
            }
            if not selective:
                unblocked += 1
                continue
            for key in selective:
                buckets[key].append(index)
        pairs: set[tuple[int, int]] = set()
        oversized = 0
        for members in buckets.values():
            if len(members) < _MIN_BLOCKS:
                continue
            if len(members) > self._policy.max_block_size:
                oversized += 1
                continue
            pairs.update(combinations(sorted(members), 2))
        return pairs, len(buckets), oversized, unblocked

    def _mark_ambiguity(
        self, results: Sequence[MatchResult], clusters: Sequence[tuple[str, ...]]
    ) -> tuple[MatchResult, ...]:
        """Flag the pairs a person has to choose between, and only those.

        Ambiguity is a property of an open question, not of a decision: a hard
        identifier that matches is not made doubtful by a second record carrying
        the same number (those three are one entity, not a tie), and a rejected
        pair is not a candidate at all. So only ``probable`` results are weighed,
        and two candidates only tie when they point at different entities.
        """
        cluster_of = {
            record_id: index for index, cluster in enumerate(clusters) for record_id in cluster
        }
        by_record: dict[str, list[MatchResult]] = defaultdict(list)
        for result in results:
            if result.decision is not Decision.PROBABLE:
                continue
            by_record[result.left_id].append(result)
            by_record[result.right_id].append(result)
        ambiguous: set[tuple[str, str]] = set()
        for record_id, candidates in by_record.items():
            if len(candidates) < _MIN_BLOCKS:
                continue
            ordered = sorted(candidates, key=lambda item: (-item.confidence, item.pair))
            top = ordered[0]
            top_cluster = self._partner_cluster(top, record_id, cluster_of)
            tied = [
                item
                for item in ordered[1:]
                if top.confidence - item.confidence <= self._policy.tie_margin + _FLOAT_EPSILON
                and self._partner_cluster(item, record_id, cluster_of) != top_cluster
            ]
            if tied:
                ambiguous.update(item.pair for item in (top, *tied))
        if not ambiguous:
            return tuple(results)
        note = (
            f"two candidates in different entities score within the tie margin "
            f"{self._policy.tie_margin}, so a person has to choose"
        )
        return tuple(
            replace(result, ambiguous=True, notes=(*result.notes, note))
            if result.pair in ambiguous
            else result
            for result in results
        )

    @staticmethod
    def _partner_cluster(result: MatchResult, record_id: str, cluster_of: dict[str, int]) -> int:
        """The entity the other side of ``result`` already belongs to."""
        other = result.right_id if result.left_id == record_id else result.left_id
        return cluster_of.get(other, -1)
