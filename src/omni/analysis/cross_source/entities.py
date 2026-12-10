"""Turning pair decisions into entities, and refusing the groupings that contradict.

The engine decides one pair at a time, and a set-level merge is where that goes
wrong quietly. A and B agree, B and C agree, and A and C carry two different tax
numbers: a plain union of the confirmed pairs then puts all three records into one
entity that holds two tax numbers, while the same run's log says A and C are two
entities. Nothing raises, the entity is wrong, and it is wrong in the direction that
reaches a report and then a tax return.

This module owns that level. Only a decision the policy allows to merge is merged,
and one invariant is then enforced on the result: **inside one entity, a kind of
hard identifier holds one value.** When a merge would put two values of the same
kind in one entity, the merge is refused, the refusal is written down with the
values that caused it and a reason a person can read, and the pair stays in front of
a reviewer. The data contradicts itself, and which of the two numbers is right is
the user's decision, not the module's.

The refusal is recorded against the pair that was confirmed, not against the record
that happened to be processed second, because the pair is what a reviewer can look
at: two rows that agree, and a third that makes them impossible together.

Nothing here depends on the order the records arrived in. Records are processed in
id order and the output is sorted, so the same sightings produce the same entities
whatever order the sources were read in.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Final

from omni.analysis.cross_source.records import (
    HARD_IDENTIFIER_KINDS,
    IDENTIFIER_LABELS_AR,
    EntityRecord,
    IdentifierKind,
)

if TYPE_CHECKING:
    from omni.analysis.cross_source.engine import MatchPolicy, MatchResult

__all__ = ["RefusedMerge", "build_entities"]

#: An entity of one record is not an entity; a group needs at least this many.
_MIN_ENTITY_MEMBERS: Final[int] = 2

#: The decisions that join records, by value, so this module does not import the
#: engine that imports it. A merge policy adds ``probable`` to the set.
_MERGE_VALUES: Final[frozenset[str]] = frozenset({"confirmed"})


@dataclass(frozen=True, slots=True)
class RefusedMerge:
    """A confirmed pair the resolver would not merge, and the values that stopped it.

    ``left_values`` and ``right_values`` are the two sets of one hard identifier
    kind that the two entities hold. They are the whole reason: one entity can carry
    one tax number, so a pair whose entities carry two cannot be one entity.
    """

    left_id: str
    right_id: str
    kind: IdentifierKind
    left_values: tuple[str, ...] = ()
    right_values: tuple[str, ...] = ()

    @property
    def label_ar(self) -> str:
        """The identifier's name in the product's language."""
        return IDENTIFIER_LABELS_AR[self.kind]

    @property
    def reason(self) -> str:
        """Why the merge was refused, in one sentence a reviewer can act on."""
        return (
            f"{self.left_id} and {self.right_id} agree as a pair, but merging them would "
            f"put two different {self.kind.value} values in one entity "
            f"({', '.join(self.left_values) or '-'} and "
            f"{', '.join(self.right_values) or '-'}); one of the two numbers is wrong, "
            f"so a person has to say which"
        )

    @property
    def reason_ar(self) -> str:
        """The same sentence in the product's language, for the review screen."""
        left = "، ".join(self.left_values) or "-"
        right = "، ".join(self.right_values) or "-"
        return (
            f"{self.left_id} و{self.right_id} متطابقان كزوج، لكن ضمّهما يجعل كيانًا واحدًا "
            f"يحمل رقمين مختلفين في {self.label_ar} ({left} و{right}). واحد من الرقمين "
            f"غلط، والقرار للمستخدم."
        )

    def to_dict(self) -> dict[str, object]:
        """A JSON-ready view, with both the English and the Arabic reason."""
        return {
            "left_id": self.left_id,
            "right_id": self.right_id,
            "kind": self.kind.value,
            "label_ar": self.label_ar,
            "left_values": list(self.left_values),
            "right_values": list(self.right_values),
            "reason": self.reason,
            "reason_ar": self.reason_ar,
        }


def _hard_values(record: EntityRecord) -> dict[str, tuple[str, ...]]:
    """The record's hard identifiers by kind, in the order they were written."""
    found: dict[str, list[str]] = {}
    for item in record.identifiers:
        if item.kind not in HARD_IDENTIFIER_KINDS:
            continue
        values = found.setdefault(item.kind.value, [])
        if item.key not in values:
            values.append(item.key)
    return {kind: tuple(values) for kind, values in found.items()}


def _fits(values: dict[str, tuple[str, ...]], held: dict[str, tuple[str, ...]]) -> bool:
    """Whether a record can join a group without putting two values in one kind."""
    for kind, keys in values.items():
        known = held.get(kind, ())
        if known and not set(known) & set(keys):
            return False
    return True


def _split(members: Sequence[str], by_id: dict[str, EntityRecord]) -> list[list[str]]:
    """Split one connected component into entities that hold one value per kind.

    Records are placed in id order into the first entity that can hold them, so the
    result is the same on every run and on every machine. The first record of a
    component therefore anchors it: the rest join it while they agree with it.
    """
    parts: list[list[str]] = []
    held: list[dict[str, tuple[str, ...]]] = []
    for record_id in sorted(members):
        values = _hard_values(by_id[record_id])
        for index, keys in enumerate(held):
            if not _fits(values, keys):
                continue
            parts[index].append(record_id)
            for kind, added in values.items():
                keys[kind] = tuple(dict.fromkeys((*keys.get(kind, ()), *added)))
            break
        else:
            parts.append([record_id])
            held.append(dict(values))
    return parts


def _entity_values(
    clusters: Sequence[tuple[str, ...]], by_id: dict[str, EntityRecord]
) -> list[dict[str, tuple[str, ...]]]:
    """What each entity holds per hard identifier kind, in the order it was read."""
    collected: list[dict[str, tuple[str, ...]]] = []
    for cluster in clusters:
        held: dict[str, list[str]] = defaultdict(list)
        for record_id in cluster:
            for kind, keys in _hard_values(by_id[record_id]).items():
                for key in keys:
                    if key not in held[kind]:
                        held[kind].append(key)
        collected.append({kind: tuple(keys) for kind, keys in held.items()})
    return collected


def _refusal(
    left_id: str,
    right_id: str,
    left: dict[str, tuple[str, ...]],
    right: dict[str, tuple[str, ...]],
) -> RefusedMerge | None:
    """Describe the two values that keep two entities apart, or return None."""
    for kind in sorted(set(left) & set(right)):
        if set(left[kind]) & set(right[kind]):
            continue
        return RefusedMerge(
            left_id=left_id,
            right_id=right_id,
            kind=IdentifierKind(kind),
            left_values=left[kind],
            right_values=right[kind],
        )
    return None


def build_entities(
    records: Iterable[EntityRecord],
    results: Sequence[MatchResult],
    policy: MatchPolicy,
) -> tuple[tuple[tuple[str, ...], ...], tuple[RefusedMerge, ...]]:
    """Group the records the decisions joined, and refuse the groupings that contradict.

    Returns the entities (sorted, each a sorted tuple of record ids) and the merges
    that were refused. A refused merge is a pair the decisions confirmed whose two
    ends carry two different values of one hard identifier kind: the invariant wins
    over the pair, and the pair goes to a person.
    """
    items = tuple(records)
    by_id = {record.record_id: record for record in items}
    merge_values = set(_MERGE_VALUES)
    if policy.merge_probable:
        merge_values.add("probable")
    merged = [
        result
        for result in results
        if result.decision.value in merge_values and not result.ambiguous
    ]
    parent = {record.record_id: record.record_id for record in items}

    def find(record_id: str) -> str:
        """The root of one record's group, flattening the path on the way."""
        root = record_id
        while parent[root] != root:
            parent[root] = parent[parent[root]]
            root = parent[root]
        return root

    for result in merged:
        left_root, right_root = find(result.left_id), find(result.right_id)
        if left_root != right_root:
            parent[right_root] = left_root

    components: dict[str, list[str]] = defaultdict(list)
    for record in items:
        components[find(record.record_id)].append(record.record_id)

    clusters: list[tuple[str, ...]] = []
    for members in components.values():
        if len(members) < _MIN_ENTITY_MEMBERS:
            clusters.append(tuple(sorted(members)))
            continue
        for part in _split(members, by_id):
            clusters.append(tuple(sorted(part)))
    clusters.sort()

    entity_of = {
        record_id: index for index, cluster in enumerate(clusters) for record_id in cluster
    }
    held = _entity_values(clusters, by_id)
    refusals: list[RefusedMerge] = []
    for result in merged:
        left_index, right_index = entity_of[result.left_id], entity_of[result.right_id]
        if left_index == right_index:
            continue
        refusal = _refusal(result.left_id, result.right_id, held[left_index], held[right_index])
        if refusal is not None:
            refusals.append(refusal)
    refusals.sort(key=lambda item: (item.left_id, item.right_id))
    return tuple(clusters), tuple(refusals)
