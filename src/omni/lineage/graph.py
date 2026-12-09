"""The lineage graph: nodes, edges, ancestor/descendant queries and value tracing.

The record models in :mod:`omni.lineage.models` define the wire format; this
module is the in-memory engine that stores many records, keeps them consistent,
detects cycles, and answers the question the UI asks when a user clicks a number:
"show me everything that happened between the source and this cell".
"""

from __future__ import annotations

from dataclasses import dataclass, field

from omni.core.exceptions import OmniError
from omni.lineage.models import EdgeRole, LineageEdge, LineageNode, LineageRecord, NodeKind


@dataclass(slots=True)
class TraceStep:
    """One step of a trace, ordered from source to output."""

    node: LineageNode
    role: EdgeRole
    depth: int


@dataclass(slots=True)
class LineageGraph:
    """A directed acyclic graph of provenance nodes."""

    _nodes: dict[str, LineageNode] = field(default_factory=dict)
    _edges: list[LineageEdge] = field(default_factory=list)
    _incoming: dict[str, list[LineageEdge]] = field(default_factory=dict)
    _outgoing: dict[str, list[LineageEdge]] = field(default_factory=dict)

    # ---- mutation -----------------------------------------------------
    def add_node(self, node: LineageNode) -> None:
        """Add a node; re-adding the same id with different content is an error."""
        existing = self._nodes.get(node.node_id)
        if existing is not None and existing != node:
            raise OmniError(
                "lineage node id reused with different content",
                code="OMNI-DATA-003",
                context={"node_id": node.node_id},
            )
        self._nodes[node.node_id] = node

    def add_edge(self, edge: LineageEdge) -> None:
        """Add an edge, rejecting unknown endpoints and cycles."""
        for endpoint in (edge.from_node, edge.to_node):
            if endpoint not in self._nodes:
                raise OmniError(
                    "lineage edge references an unknown node",
                    code="OMNI-DATA-004",
                    context={"edge_id": edge.edge_id, "node": endpoint},
                )
        if edge in self._edges:
            return
        self._edges.append(edge)
        self._outgoing.setdefault(edge.from_node, []).append(edge)
        self._incoming.setdefault(edge.to_node, []).append(edge)
        if self._has_cycle():
            self._edges.pop()
            self._outgoing[edge.from_node].remove(edge)
            self._incoming[edge.to_node].remove(edge)
            raise OmniError(
                "lineage edge would create a cycle",
                code="OMNI-DATA-005",
                context={"edge_id": edge.edge_id},
            )

    def add_record(self, record: LineageRecord) -> None:
        """Add every node and edge of a record."""
        for node in record.nodes:
            self.add_node(node)
        for edge in record.edges:
            self.add_edge(edge)

    # ---- queries ------------------------------------------------------
    def node(self, node_id: str) -> LineageNode:
        """Return a node or raise."""
        try:
            return self._nodes[node_id]
        except KeyError as exc:
            raise OmniError(
                "unknown lineage node",
                code="OMNI-DATA-006",
                context={"node_id": node_id},
            ) from exc

    def has(self, node_id: str) -> bool:
        """True when the node exists."""
        return node_id in self._nodes

    def nodes(self) -> list[LineageNode]:
        """Every node, in insertion order; the interface draws these."""
        return list(self._nodes.values())

    def edges(self) -> list[LineageEdge]:
        """Every edge, in insertion order."""
        return list(self._edges)

    @property
    def node_count(self) -> int:
        """Number of nodes."""
        return len(self._nodes)

    @property
    def edge_count(self) -> int:
        """Number of edges."""
        return len(self._edges)

    def ancestors(self, node_id: str) -> list[LineageNode]:
        """Every node this node depends on, breadth first, nearest first."""
        return [step.node for step in self.trace(node_id)]

    def trace(self, node_id: str) -> list[TraceStep]:
        """Walk backwards from ``node_id`` to the sources, ordered by distance."""
        self.node(node_id)
        seen: dict[str, TraceStep] = {}
        queue: list[tuple[str, int]] = [(node_id, 0)]
        while queue:
            current, depth = queue.pop(0)
            for edge in self._incoming.get(current, []):
                if edge.from_node in seen:
                    continue
                seen[edge.from_node] = TraceStep(
                    node=self._nodes[edge.from_node], role=edge.role, depth=depth + 1
                )
                queue.append((edge.from_node, depth + 1))
        return sorted(seen.values(), key=lambda step: (step.depth, step.node.node_id))

    def sources_of(self, node_id: str) -> list[LineageNode]:
        """Only the source nodes an output descends from."""
        return [step.node for step in self.trace(node_id) if step.node.kind is NodeKind.SOURCE]

    def descendants(self, node_id: str) -> list[LineageNode]:
        """Every node that depends on this one."""
        self.node(node_id)
        seen: dict[str, int] = {}
        queue: list[tuple[str, int]] = [(node_id, 0)]
        while queue:
            current, depth = queue.pop(0)
            for edge in self._outgoing.get(current, []):
                if edge.to_node in seen:
                    continue
                seen[edge.to_node] = depth + 1
                queue.append((edge.to_node, depth + 1))
        return [
            self._nodes[identifier]
            for identifier, _ in sorted(seen.items(), key=lambda item: (item[1], item[0]))
        ]

    def _has_cycle(self) -> bool:
        colour: dict[str, int] = {}

        def visit(node_id: str) -> bool:
            colour[node_id] = 1
            for edge in self._outgoing.get(node_id, []):
                state = colour.get(edge.to_node, 0)
                if state == 1:
                    return True
                if state == 0 and visit(edge.to_node):
                    return True
            colour[node_id] = 2
            return False

        return any(colour.get(node_id, 0) == 0 and visit(node_id) for node_id in list(self._nodes))

    def to_dot(self) -> str:
        """Render the graph as Graphviz DOT (for debugging and documentation)."""
        lines = ["digraph lineage {", "  rankdir=LR;"]
        for node in self._nodes.values():
            label = f"{node.kind.value}: {node.label}".replace('"', "'")
            lines.append(f'  "{node.node_id}" [label="{label}"];')
        for edge in self._edges:
            lines.append(f'  "{edge.from_node}" -> "{edge.to_node}" [label="{edge.role.value}"];')
        lines.append("}")
        return "\n".join(lines)
