"""A match decision as the project's own provenance record.

:mod:`omni.provenance.models` already says what a trustworthy value looks like: at
least one source with a digest, an explicit method, a confidence with a stated
basis, and a review flag whenever the score is low. A match decision is such a
value - "these two rows are one customer" - so it goes through that model rather
than inventing a parallel one.

The bridge deliberately does not invent digests. It takes the two
:class:`~omni.provenance.models.SourceRef` objects the reader already built, so a
decision can only be dressed in provenance when the importer really does know
which bytes each row came from.
"""

from __future__ import annotations

from datetime import UTC, datetime

from omni import ENGINE_VERSION
from omni.analysis.cross_source.engine import Decision, MatchResult
from omni.core.exceptions import OmniValueError
from omni.core.ids import stable_id
from omni.provenance.models import (
    REVIEW_THRESHOLD,
    Actor,
    ActorKind,
    Confidence,
    ConfidenceBasis,
    Method,
    MethodRecord,
    Provenance,
    SourceRef,
    WholeSourceLocation,
)

#: The component name that appears in the audit trail.
TOOL_NAME = "omni.analysis.cross_source"

#: The longest note the provenance contract accepts.
_MAX_NOTE: int = 2000


def _basis(result: MatchResult) -> ConfidenceBasis:
    """How the confidence was arrived at, in the contract's own vocabulary."""
    decided_by_identifier = result.rule.startswith("identifier.") and result.rule.endswith(
        ".equal"
    )
    if result.decision is Decision.CONFIRMED and decided_by_identifier:
        return ConfidenceBasis.EXACT
    return ConfidenceBasis.DETERMINISTIC_RULE


def _needs_review(result: MatchResult) -> bool:
    """Whether a person should look at this decision before it is used.

    A score below the contract's review threshold always needs a look, and so does
    any decision that did not reach ``confirmed``: a probable match is a question,
    and a conflict between two records with the same name is exactly the kind of
    thing an auditor wants to see for himself.
    """
    return result.decision is not Decision.CONFIRMED or result.confidence < REVIEW_THRESHOLD


def decision_provenance(
    result: MatchResult,
    *,
    left_ref: SourceRef,
    right_ref: SourceRef,
    lineage_node_id: str,
    created_at: datetime | None = None,
    policy_fingerprint: str = "",
    actor_id: str = TOOL_NAME,
) -> Provenance:
    """Build the provenance record for one match decision.

    ``left_ref`` and ``right_ref`` are the two sources the records were read from.
    The method is ``join`` because that is what the decision is: two sources read
    together to answer a question neither answers alone.
    """
    if left_ref.source_id == right_ref.source_id:
        raise OmniValueError(
            "the two sides of a match need two distinct sources",
            code="OMNI-XSRC-030",
            context={"source_id": left_ref.source_id},
        )
    score = round(result.confidence, 6)
    basis = _basis(result)
    confidence = Confidence(
        score=score,
        basis=basis,
        signals={"field_score": round(result.field_score, 6), "confidence": score},
        review_required=_needs_review(result),
    )
    parameters = {
        "decision": result.decision.value,
        "rule": result.rule,
        "source_pair": result.source_pair,
    }
    if policy_fingerprint:
        parameters["policy_fingerprint"] = policy_fingerprint
    stamp = created_at or datetime.now(UTC)
    return Provenance(
        value_id=stable_id(
            "match",
            {
                "left": result.left_id,
                "right": result.right_id,
                "rule": result.rule,
                "decision": result.decision.value,
                "confidence": score,
            },
        ),
        sources=[left_ref, right_ref],
        location=WholeSourceLocation(),
        method=MethodRecord(
            name=Method.JOIN,
            tool=TOOL_NAME,
            tool_version=ENGINE_VERSION,
            parameters=parameters,
        ),
        confidence=confidence,
        lineage_node_id=lineage_node_id,
        transformation_ids=[f"cross_source.{result.rule}"],
        actor=Actor(kind=ActorKind.SYSTEM, actor_id=actor_id),
        created_at=stamp,
        notes=result.explain()[:_MAX_NOTE],
    )
