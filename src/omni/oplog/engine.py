"""The operation log and the replay engine.

A pipeline is a list of ``(operation name, JSON parameters)``. Running it produces
a new dataset at every step and appends one :class:`Operation` to the log. The log
is hash-chained, so removing or editing an entry breaks the chain and is detected.

Replay re-runs the same parameters against the same source and compares the final
dataset hash. If the hashes differ, the run is not reproducible and the result
must not be exported - the engine says so instead of hoping.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Final

from omni import ENGINE_VERSION
from omni.core.exceptions import OmniError
from omni.core.ids import canonical_json, sha256_hex, stable_id
from omni.dataset.frame import Dataset, OpContext
from omni.lineage.graph import LineageGraph
from omni.lineage.models import EdgeRole, LineageEdge, LineageNode, NodeKind
from omni.provenance.models import Actor, Method

#: Which provenance method each operation produces.
METHOD_BY_OP: Final[dict[str, Method]] = {
    "filter": Method.DIRECT_READ,
    "select": Method.DIRECT_READ,
    "head": Method.DIRECT_READ,
    "sort_by": Method.DIRECT_READ,
    "with_column": Method.COMPUTATION,
    "group_by": Method.AGGREGATION,
    "join": Method.JOIN,
}


def method_for(operation: str) -> Method:
    """Return the provenance method for an operation name."""
    try:
        return METHOD_BY_OP[operation]
    except KeyError as exc:
        raise OmniError(
            "unknown operation",
            code="OMNI-DATA-007",
            context={"operation": operation, "known": sorted(METHOD_BY_OP)},
        ) from exc


@dataclass(frozen=True, slots=True)
class Step:
    """One named operation with its JSON parameters."""

    name: str
    params: dict[str, Any]

    def signature(self) -> str:
        """Stable identifier of the step (name plus parameters)."""
        return stable_id("step", {"name": self.name, "params": self.params})


@dataclass(frozen=True, slots=True)
class Pipeline:
    """A named, ordered list of steps."""

    name: str
    steps: tuple[Step, ...]

    def __post_init__(self) -> None:
        """Reject an empty pipeline: a pipeline with no steps is not a pipeline."""
        if not self.steps:
            raise OmniError(
                "pipeline needs at least one step",
                code="OMNI-DATA-010",
                context={"pipeline": self.name},
            )

    @property
    def pipeline_id(self) -> str:
        """Content identifier of the whole pipeline."""
        return stable_id(
            "pipeline",
            {"name": self.name, "steps": [step.signature() for step in self.steps]},
        )

    def to_dict(self) -> dict[str, Any]:
        """Serialise for the log and the replay file."""
        return {
            "pipeline_id": self.pipeline_id,
            "name": self.name,
            "steps": [{"name": step.name, "params": step.params} for step in self.steps],
        }


@dataclass(frozen=True, slots=True)
class Operation:
    """One executed step, with the hashes that make it replayable."""

    op_id: str
    step: str
    params: dict[str, Any]
    input_hash: str
    output_hash: str
    engine_version: str
    created_at: datetime
    actor: str

    def to_dict(self) -> dict[str, Any]:
        """Serialise to JSON-compatible data."""
        return {
            "op_id": self.op_id,
            "step": self.step,
            "params": self.params,
            "input_hash": self.input_hash,
            "output_hash": self.output_hash,
            "engine_version": self.engine_version,
            "created_at": self.created_at.isoformat(),
            "actor": self.actor,
        }


@dataclass(slots=True)
class OperationLog:
    """An append-only, hash-chained operation log."""

    entries: list[Operation] = field(default_factory=list)
    _chain: list[str] = field(default_factory=list)

    def append(self, operation: Operation) -> str:
        """Append an operation and return the new chain hash."""
        previous = self._chain[-1] if self._chain else "GENESIS"
        digest = sha256_hex(canonical_json({"prev": previous, "op": operation.to_dict()}))
        self.entries.append(operation)
        self._chain.append(digest)
        return digest

    @property
    def head(self) -> str:
        """The current chain hash (``GENESIS`` when empty)."""
        return self._chain[-1] if self._chain else "GENESIS"

    def verify(self) -> bool:
        """Recompute the chain and report whether it is intact."""
        previous = "GENESIS"
        for operation, stored in zip(self.entries, self._chain, strict=True):
            expected = sha256_hex(canonical_json({"prev": previous, "op": operation.to_dict()}))
            if expected != stored:
                return False
            previous = stored
        return True

    def to_dict(self) -> dict[str, Any]:
        """Serialise the log with its chain."""
        return {
            "entries": [operation.to_dict() for operation in self.entries],
            "chain": list(self._chain),
            "head": self.head,
        }


@dataclass(frozen=True, slots=True)
class ReplayResult:
    """Outcome of re-running a pipeline."""

    ok: bool
    expected_hash: str
    actual_hash: str
    steps: int
    pipeline_id: str

    def to_dict(self) -> dict[str, Any]:
        """Serialise the result."""
        return {
            "ok": self.ok,
            "expected_hash": self.expected_hash,
            "actual_hash": self.actual_hash,
            "steps": self.steps,
            "pipeline_id": self.pipeline_id,
        }


@dataclass(slots=True)
class Engine:
    """Runs pipelines, records lineage and appends to the operation log."""

    graph: LineageGraph
    log: OperationLog
    actor: Actor = field(
        default_factory=lambda: Actor(kind="system", actor_id="engine")  # type: ignore[arg-type]
    )

    def _ensure_input_node(self, dataset: Dataset) -> None:
        """Make sure the dataset's own node exists in the graph."""
        if self.graph.has(dataset.lineage_node_id):
            return
        first_source = next(iter(dataset.sources.values()), None)
        self.graph.add_node(
            LineageNode(
                node_id=dataset.lineage_node_id,
                kind=NodeKind.SOURCE if first_source is not None else NodeKind.DATASET,
                label=dataset.label,
                content_hash=first_source.sha256
                if first_source is not None
                else dataset.content_hash,
                created_at=datetime.now(UTC),
                engine_version=ENGINE_VERSION,
                attributes={"rows": str(dataset.num_rows)},
            )
        )

    def run(self, dataset: Dataset, pipeline: Pipeline) -> Dataset:
        """Execute every step and return the final dataset."""
        self._ensure_input_node(dataset)
        current = dataset
        for position, step in enumerate(pipeline.steps):
            input_hash = current.content_hash
            op_id = stable_id(
                "op",
                {
                    "step": step.name,
                    "params": step.params,
                    "input": input_hash,
                    "engine": ENGINE_VERSION,
                },
            )
            operation_node = LineageNode(
                node_id=f"op:{op_id[:20]}:{position}",
                kind=NodeKind.OPERATION,
                label=step.name,
                created_at=datetime.now(UTC),
                engine_version=ENGINE_VERSION,
                attributes={
                    "op_id": op_id,
                    "params": canonical_json(step.params).decode("utf-8")[:400],
                },
            )
            result_node_id = f"ds:{op_id[:20]}:{position}"
            self.graph.add_node(operation_node)
            produced = current.apply(
                step.name,
                step.params,
                OpContext(op_id=op_id, method=method_for(step.name), params=step.params),
                lineage_node_id=result_node_id,
            )
            dataset_node = LineageNode(
                node_id=result_node_id,
                kind=NodeKind.DATASET,
                label=produced.label,
                content_hash=produced.content_hash,
                created_at=datetime.now(UTC),
                engine_version=ENGINE_VERSION,
                attributes={"rows": str(produced.num_rows)},
            )
            self.graph.add_node(dataset_node)
            self.graph.add_edge(
                LineageEdge(
                    edge_id=f"e:{op_id[:12]}:{position}:in",
                    from_node=current.lineage_node_id,
                    to_node=operation_node.node_id,
                    role=EdgeRole.INPUT,
                )
            )
            self.graph.add_edge(
                LineageEdge(
                    edge_id=f"e:{op_id[:12]}:{position}:out",
                    from_node=operation_node.node_id,
                    to_node=dataset_node.node_id,
                    role=EdgeRole.OUTPUT,
                )
            )
            self.log.append(
                Operation(
                    op_id=op_id,
                    step=step.name,
                    params=dict(step.params),
                    input_hash=input_hash,
                    output_hash=produced.content_hash,
                    engine_version=ENGINE_VERSION,
                    created_at=datetime.now(UTC),
                    actor=self.actor.actor_id,
                )
            )
            current = produced
        return current

    def replay(self, pipeline: Pipeline, *, expected_hash: str, rebuild: Any) -> ReplayResult:
        """Re-run ``pipeline`` from ``rebuild()`` and compare the final hash."""
        fresh = Engine(graph=LineageGraph(), log=OperationLog(), actor=self.actor)
        result = fresh.run(rebuild(), pipeline)
        actual = result.content_hash
        return ReplayResult(
            ok=actual == expected_hash,
            expected_hash=expected_hash,
            actual_hash=actual,
            steps=len(pipeline.steps),
            pipeline_id=pipeline.pipeline_id,
        )
