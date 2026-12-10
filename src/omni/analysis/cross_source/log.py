"""The written record of a reconciliation: what matched, by which rule, how sure.

The project's rule is that no value reaches a report without its provenance, and a
match decision is a value like any other: the screen will show "same entity" next
to a customer's name, and a reviewer has to be able to ask why. This log answers
that with three things for every pair - the decision, the rule that decided it,
and the score - and keeps the evidence that produced the score.

The log is content-addressable in everything except its timestamp: the same
records under the same policy produce the same decisions in the same order, so two
runs can be compared byte for byte, and the policy fingerprint says which rules
produced them.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Final

from omni.analysis.cross_source.engine import Decision, MatchResult, Reconciliation
from omni.analysis.cross_source.entities import RefusedMerge

#: The log's own format version, bumped when a field changes meaning.
LOG_VERSION: Final[str] = "1.0"


@dataclass(frozen=True, slots=True)
class DecisionLog:
    """Every decision of one reconciliation, with the policy that produced them."""

    policy_fingerprint: str
    created_at: str
    records: int
    candidate_pairs: int
    blocks: int
    oversized_blocks: int
    unblocked_records: int
    counts: tuple[tuple[str, int], ...] = ()
    decisions: tuple[MatchResult, ...] = ()
    refused_merges: tuple[RefusedMerge, ...] = ()

    @classmethod
    def from_reconciliation(
        cls, reconciliation: Reconciliation, *, created_at: str = ""
    ) -> DecisionLog:
        """Build the log from a finished reconciliation."""
        stamp = created_at or datetime.now(UTC).isoformat(timespec="seconds")
        return cls(
            policy_fingerprint=reconciliation.policy.fingerprint(),
            created_at=stamp,
            records=reconciliation.records,
            candidate_pairs=reconciliation.candidate_pairs,
            blocks=reconciliation.blocks,
            oversized_blocks=reconciliation.oversized_blocks,
            unblocked_records=reconciliation.unblocked_records,
            counts=tuple(sorted(reconciliation.counts.items())),
            decisions=reconciliation.results,
            refused_merges=reconciliation.refusals,
        )

    @property
    def review_count(self) -> int:
        """How many pairs a person still has to look at."""
        return sum(
            1 for item in self.decisions if item.decision is Decision.PROBABLE or item.ambiguous
        )

    def to_dict(self) -> dict[str, object]:
        """A JSON-ready view of the whole log."""
        return {
            "log_version": LOG_VERSION,
            "created_at": self.created_at,
            "policy_fingerprint": self.policy_fingerprint,
            "records": self.records,
            "candidate_pairs": self.candidate_pairs,
            "blocks": self.blocks,
            "oversized_blocks": self.oversized_blocks,
            "unblocked_records": self.unblocked_records,
            "counts": dict(self.counts),
            "review_required": self.review_count,
            "refused_merge_count": len(self.refused_merges),
            "refused_merges": [refusal.to_dict() for refusal in self.refused_merges],
            "decisions": [item.to_dict() for item in self.decisions],
        }

    def to_json(self) -> str:
        """The log as canonical JSON: sorted keys, no ASCII escaping, no floats lost."""
        return json.dumps(self.to_dict(), ensure_ascii=False, sort_keys=True, indent=2)

    def explain(self) -> tuple[str, ...]:
        """One line per decision, for a working paper or a screen."""
        header = (
            f"decision log v{LOG_VERSION} at {self.created_at} under policy "
            f"{self.policy_fingerprint[:12]}: {self.records} record(s), "
            f"{self.candidate_pairs} pair(s) compared, "
            f"{self.review_count} waiting for review, "
            f"{len(self.refused_merges)} merge(s) refused"
        )
        return (
            header,
            *(item.explain() for item in self.decisions),
            *(refusal.reason for refusal in self.refused_merges),
        )
