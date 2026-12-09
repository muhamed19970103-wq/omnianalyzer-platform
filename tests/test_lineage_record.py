"""Tests for lineage record consistency."""

from __future__ import annotations

import pytest
from pydantic import ValidationError
from tests.factories import FIXED_NOW, lineage_record

from omni.lineage.models import EdgeRole, LineageEdge, LineageNode, LineageRecord, NodeKind


def test_valid_record_hashes_stably() -> None:
    first = lineage_record()
    second = lineage_record()
    assert first.content_hash == second.content_hash
    assert len(first.content_hash) == 64


def test_edge_must_reference_known_node() -> None:
    record = lineage_record()
    with pytest.raises(ValidationError, match="unknown node"):
        LineageRecord(
            record_id="r2",
            nodes=record.nodes,
            edges=[
                LineageEdge(edge_id="e9", from_node="node-1", to_node="ghost", role=EdgeRole.OUTPUT)
            ],
        )


def test_self_loop_is_rejected() -> None:
    with pytest.raises(ValidationError, match="itself"):
        LineageEdge(edge_id="e1", from_node="n1", to_node="n1", role=EdgeRole.INPUT)


def test_duplicate_edge_is_rejected() -> None:
    record = lineage_record()
    with pytest.raises(ValidationError, match="duplicate edge"):
        LineageRecord(record_id="r3", nodes=record.nodes, edges=[*record.edges, *record.edges])


def test_source_node_requires_content_hash() -> None:
    with pytest.raises(ValidationError, match="content hash"):
        LineageNode(
            node_id="n1",
            kind=NodeKind.SOURCE,
            label="x",
            created_at=FIXED_NOW,
            engine_version="0.1.0",
        )


def test_duplicate_node_ids_are_rejected() -> None:
    node = LineageNode(
        node_id="n1",
        kind=NodeKind.DATASET,
        label="d",
        created_at=FIXED_NOW,
        engine_version="0.1.0",
    )
    with pytest.raises(ValidationError, match="unique"):
        LineageRecord(record_id="r4", nodes=[node, node], edges=[])
