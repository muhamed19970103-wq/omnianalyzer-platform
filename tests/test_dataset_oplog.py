"""Dataset immutability, provenance survival, replay determinism, audit chain."""

from __future__ import annotations

import dataclasses
from datetime import UTC, datetime
from pathlib import Path

import pytest

from omni.audit.trail import AuditEvent, AuditTrail
from omni.core.exceptions import OmniError
from omni.dataset.frame import Dataset, OpContext, load_csv
from omni.lineage.graph import LineageGraph
from omni.oplog.engine import Engine, OperationLog, Pipeline, Step
from omni.provenance.models import Actor, ActorKind, Method

SALES = Path(__file__).resolve().parents[1] / "examples" / "sales.csv"


def _load() -> Dataset:
    return load_csv(SALES, source_id="src-sales", lineage_node_id="node:source")


def _pipeline() -> Pipeline:
    return Pipeline(
        name="test",
        steps=(
            Step("filter", {"column": "qty", "operator": "ge", "value": 2}),
            Step(
                "with_column",
                {
                    "name": "line_total",
                    "expr": {"op": "mul", "args": [{"col": "qty"}, {"col": "unit_price"}]},
                },
            ),
            Step("group_by", {"keys": ["region"], "measures": {"total": "line_total"}}),
            Step("sort_by", {"keys": [{"column": "total", "descending": True}]}),
            Step("head", {"n": 3}),
        ),
    )


def test_loading_is_deterministic() -> None:
    assert _load().content_hash == _load().content_hash


def test_source_is_never_modified() -> None:
    before = SALES.read_bytes()
    dataset = _load()
    dataset.apply(
        "with_column",
        {"name": "x", "expr": {"op": "add", "args": [{"col": "qty"}, {"const": 1}]}},
        OpContext("op", Method.COMPUTATION, {}),
    )
    assert SALES.read_bytes() == before


def test_money_is_exact_not_float() -> None:
    dataset = _load().apply(
        "with_column",
        {
            "name": "line_total",
            "expr": {"op": "mul", "args": [{"col": "qty"}, {"col": "unit_price"}]},
        },
        OpContext("op", Method.COMPUTATION, {}),
    )
    values = dataset.table["line_total"].to_pylist()
    assert str(values[0]) == "1255.0000"
    assert str(dataset.schema.to_dict()["line_total"]).startswith("decimal")


def test_operation_returns_a_new_dataset() -> None:
    dataset = _load()
    filtered = dataset.apply(
        "filter",
        {"column": "qty", "operator": "ge", "value": 5},
        OpContext("op", Method.DIRECT_READ, {}),
    )
    assert dataset.num_rows == 5
    assert filtered.num_rows == 3
    assert dataset.content_hash != filtered.content_hash


def test_origins_survive_every_transformation() -> None:
    engine = Engine(
        graph=LineageGraph(), log=OperationLog(), actor=Actor(kind=ActorKind.SYSTEM, actor_id="t")
    )
    result = engine.run(_load(), _pipeline())
    for row in range(result.num_rows):
        assert result.origins[row].cells, f"row {row} lost its source"
        provenance = result.provenance_for(row, "total")
        assert provenance.sources[0].sha256
        assert provenance.method.name is Method.AGGREGATION


def test_replay_produces_an_identical_hash() -> None:
    engine = Engine(
        graph=LineageGraph(), log=OperationLog(), actor=Actor(kind=ActorKind.SYSTEM, actor_id="t")
    )
    result = engine.run(_load(), _pipeline())
    replayed = engine.replay(_pipeline(), expected_hash=result.content_hash, rebuild=_load)
    assert replayed.ok is True
    assert replayed.actual_hash == result.content_hash


def test_replay_detects_a_changed_pipeline() -> None:
    engine = Engine(
        graph=LineageGraph(), log=OperationLog(), actor=Actor(kind=ActorKind.SYSTEM, actor_id="t")
    )
    result = engine.run(_load(), _pipeline())
    other = Pipeline(name="other", steps=(Step("head", {"n": 1}),))
    replayed = engine.replay(other, expected_hash=result.content_hash, rebuild=_load)
    assert replayed.ok is False


def test_operation_log_chain_detects_tampering() -> None:
    engine = Engine(
        graph=LineageGraph(), log=OperationLog(), actor=Actor(kind=ActorKind.SYSTEM, actor_id="t")
    )
    engine.run(_load(), _pipeline())
    assert engine.log.verify() is True
    engine.log.entries[1] = dataclasses.replace(engine.log.entries[1], output_hash="0" * 64)
    assert engine.log.verify() is False


def test_unknown_operation_is_rejected() -> None:
    engine = Engine(
        graph=LineageGraph(), log=OperationLog(), actor=Actor(kind=ActorKind.SYSTEM, actor_id="t")
    )
    with pytest.raises(OmniError):
        engine.run(_load(), Pipeline(name="bad", steps=(Step("explode", {}),)))


def test_missing_column_is_reported_with_context() -> None:
    with pytest.raises(OmniError, match="column does not exist"):
        _load().apply(
            "filter",
            {"column": "nope", "operator": "eq", "value": 1},
            OpContext("op", Method.DIRECT_READ, {}),
        )


def test_audit_trail_chain() -> None:
    trail = AuditTrail()
    trail.record(actor="u", action="open", target="a.csv")
    trail.record(actor="u", action="run", target="p1")
    assert trail.verify() == (True, None)
    trail.events[0] = AuditEvent.create(
        sequence=1, actor="x", action="open", target="a.csv", at=datetime.now(UTC)
    )
    assert trail.verify()[0] is False
