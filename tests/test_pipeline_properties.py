"""Property-based tests: any random pipeline must replay to the same hash.

This is the strongest determinism claim the engine can make, because the pipeline
is generated rather than written: filters, arithmetic columns, groupings, sorts
and heads in arbitrary order and with arbitrary parameters.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from omni.core.exceptions import OmniError
from omni.dataset.frame import load_csv
from omni.lineage.graph import LineageGraph
from omni.oplog.engine import Engine, OperationLog, Pipeline, Step
from omni.provenance.models import Actor, ActorKind

SALES = Path(__file__).resolve().parents[1] / "examples" / "sales.csv"
NUMERIC = ["qty"]
MEASURES = ["unit_price", "qty"]

filter_step = st.builds(
    lambda column, operator, value: Step(
        "filter", {"column": column, "operator": operator, "value": value}
    ),
    st.just("qty"),
    st.sampled_from(["ge", "le", "gt", "lt", "eq"]),
    st.integers(min_value=0, max_value=12),
)

arithmetic_step = st.builds(
    lambda name, operator, left, right: Step(
        "with_column",
        {"name": name, "expr": {"op": operator, "args": [{"col": left}, {"col": right}]}},
    ),
    st.sampled_from(["calc_a", "calc_b"]),
    st.sampled_from(["add", "sub", "mul"]),
    st.sampled_from(["qty", "unit_price"]),
    st.sampled_from(["qty", "unit_price"]),
)

group_step = st.builds(
    lambda key, measure: Step("group_by", {"keys": [key], "measures": {"total": measure}}),
    st.sampled_from(["region", "month"]),
    st.sampled_from(MEASURES),
)

sort_step = st.builds(
    lambda column, descending: Step(
        "sort_by", {"keys": [{"column": column, "descending": descending}]}
    ),
    st.sampled_from(["qty", "unit_price"]),
    st.booleans(),
)

head_step = st.builds(lambda n: Step("head", {"n": n}), st.integers(min_value=1, max_value=5))

steps = st.one_of(filter_step, arithmetic_step, group_step, sort_step, head_step)


@settings(max_examples=50, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(steps=st.lists(steps, min_size=1, max_size=4))
def test_random_pipeline_replays_to_the_same_hash(steps: list[Step]) -> None:
    pipeline = Pipeline(name="property", steps=tuple(steps))
    engine = Engine(
        graph=LineageGraph(),
        log=OperationLog(),
        actor=Actor(kind=ActorKind.SYSTEM, actor_id="property"),
    )

    def build() -> object:
        return load_csv(SALES, source_id="src", lineage_node_id="node:source")

    try:
        result = engine.run(build(), pipeline)  # type: ignore[arg-type]
    except OmniError as first:
        # A rejected pipeline must be rejected identically on a second run:
        # deterministic failure is part of determinism.
        second_engine = Engine(
            graph=LineageGraph(),
            log=OperationLog(),
            actor=Actor(kind=ActorKind.SYSTEM, actor_id="property"),
        )
        with pytest.raises(OmniError) as repeated:
            second_engine.run(build(), pipeline)  # type: ignore[arg-type]
        assert repeated.value.code == first.code  # noqa: PT017
        return
    replayed = engine.replay(pipeline, expected_hash=result.content_hash, rebuild=build)
    assert replayed.ok, f"pipeline {pipeline.to_dict()} did not replay"
    assert engine.log.verify() is True


@settings(max_examples=25, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(steps=st.lists(steps, min_size=1, max_size=3))
def test_every_output_row_keeps_a_source(steps: list[Step]) -> None:
    pipeline = Pipeline(name="origins", steps=tuple(steps))
    engine = Engine(
        graph=LineageGraph(),
        log=OperationLog(),
        actor=Actor(kind=ActorKind.SYSTEM, actor_id="property"),
    )
    try:
        result = engine.run(
            load_csv(SALES, source_id="src", lineage_node_id="node:source"), pipeline
        )
    except OmniError:
        return
    for row in range(result.num_rows):
        assert result.origins[row].cells
