"""Lineage records: the immutable graph that connects sources to outputs.

A lineage record is a *closed set* of nodes and edges that must be internally
consistent: every edge endpoint exists, no node has two edges with the same
(from, to, role) triple, and no node points at itself. The graph engine that
stores many records and answers ancestor/descendant queries is delivered in
Phase 1 (:mod:`omni.lineage.graph`); this module defines the wire format only.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated, Literal, Self

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints, model_validator

from omni.core.ids import canonical_json, sha256_hex

Sha256Hex = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]


class _Record(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", validate_assignment=True)


class NodeKind(StrEnum):
    """What a lineage node represents."""

    SOURCE = "source"
    DATASET = "dataset"
    OPERATION = "operation"
    VALUE = "value"
    RULE = "rule"
    CHART = "chart"
    REPORT = "report"
    EXPORT = "export"


class EdgeRole(StrEnum):
    """How the target depends on the source of an edge."""

    INPUT = "input"
    OUTPUT = "output"
    DERIVED_FROM = "derived_from"
    GOVERNED_BY = "governed_by"


class LineageNode(_Record):
    """One node of the lineage graph."""

    node_id: str = Field(min_length=1, max_length=200)
    kind: NodeKind
    label: str = Field(min_length=1, max_length=300)
    content_hash: Sha256Hex | None = Field(
        default=None, description="hash of the artefact this node represents, when it has bytes"
    )
    created_at: AwareDatetime
    engine_version: str = Field(min_length=1)
    attributes: dict[str, str] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _source_has_hash(self) -> Self:
        if self.kind is NodeKind.SOURCE and self.content_hash is None:
            raise ValueError("source nodes must carry the content hash of the source bytes")
        return self


class LineageEdge(_Record):
    """A directed dependency between two nodes."""

    edge_id: str = Field(min_length=1, max_length=200)
    from_node: str = Field(min_length=1)
    to_node: str = Field(min_length=1)
    role: EdgeRole

    @model_validator(mode="after")
    def _no_self_loop(self) -> Self:
        if self.from_node == self.to_node:
            raise ValueError("lineage edge cannot connect a node to itself")
        return self


class LineageRecord(_Record):
    """A consistent batch of lineage nodes and edges.

    Operation logs append one record per operation, so a record never needs to
    be rewritten; replaying the log rebuilds the whole graph.
    """

    schema_version: Literal["1.0"] = "1.0"
    record_id: str = Field(min_length=1, max_length=200)
    nodes: list[LineageNode] = Field(default_factory=list)
    edges: list[LineageEdge] = Field(default_factory=list)

    @model_validator(mode="after")
    def _edges_reference_known_nodes(self) -> Self:
        known = {node.node_id for node in self.nodes}
        for edge in self.edges:
            for endpoint in (edge.from_node, edge.to_node):
                if endpoint not in known:
                    raise ValueError(f"edge {edge.edge_id!r} references unknown node {endpoint!r}")
        return self

    @model_validator(mode="after")
    def _no_duplicate_edges(self) -> Self:
        seen: set[tuple[str, str, EdgeRole]] = set()
        for edge in self.edges:
            key = (edge.from_node, edge.to_node, edge.role)
            if key in seen:
                raise ValueError(f"duplicate edge {key!r}")
            seen.add(key)
        return self

    @model_validator(mode="after")
    def _unique_ids(self) -> Self:
        node_ids = [node.node_id for node in self.nodes]
        if len(node_ids) != len(set(node_ids)):
            raise ValueError("node_id values must be unique within a lineage record")
        edge_ids = [edge.edge_id for edge in self.edges]
        if len(edge_ids) != len(set(edge_ids)):
            raise ValueError("edge_id values must be unique within a lineage record")
        return self

    @property
    def content_hash(self) -> str:
        """SHA-256 over the canonical form of this record."""
        return sha256_hex(canonical_json(self.model_dump(mode="json")))
