"""Contract tests for the error taxonomy, quantities, text values and the lineage graph."""

from __future__ import annotations

import re
from datetime import UTC, datetime
from decimal import Decimal

import pytest

from omni.core.errors import TAXONOMY, IssueCollector, OmniIssue, Severity, issue
from omni.core.exceptions import OmniError
from omni.lineage.graph import LineageGraph
from omni.lineage.models import EdgeRole, LineageEdge, LineageNode, LineageRecord, NodeKind
from omni.values.quantity import (
    DIMENSIONLESS,
    MASS,
    UNITS,
    Dimension,
    Quantity,
    UnknownUnitError,
    get_unit,
)
from omni.values.text import (
    DigitSystem,
    Direction,
    Script,
    TextValue,
    arabic_match_key,
    detect_direction,
    detect_script,
    fold_digits,
    normalize_text,
)

CODE_PATTERN = re.compile(r"^OMNI-[A-Z]+-\d{3}$")
AWARE = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
HASH_A = "a" * 64
HASH_B = "b" * 64


# ---------------------------------------------------------------- taxonomy


def test_every_code_is_well_formed_and_bilingual() -> None:
    assert len(TAXONOMY) >= 10
    for code, spec in TAXONOMY.items():
        assert CODE_PATTERN.match(code), code
        assert spec.code == code
        assert isinstance(spec.severity, Severity)
        assert spec.message_ar.strip(), code
        assert spec.message_en.strip(), code
        assert spec.remediation_ar.strip(), code
        assert spec.remediation_en.strip(), code


def test_issue_carries_context_and_sorted_keys() -> None:
    item = issue("OMNI-VAL-001", value="x", field="qty")
    assert isinstance(item, OmniIssue)
    assert item.code == "OMNI-VAL-001"
    assert item.to_dict()["context"] == {"field": "qty", "value": "x"}


def test_unknown_code_is_a_core_error() -> None:
    with pytest.raises(OmniError) as raised:
        issue("OMNI-NOPE-999")
    assert raised.value.code == "OMNI-CORE-001"


def test_collector_separates_warnings_from_blocking_errors() -> None:
    warning_code = next(
        code for code, spec in TAXONOMY.items() if spec.severity is Severity.WARNING
    )
    collector = IssueCollector()
    collector.warn(warning_code, note="first")
    assert collector.has_blocking is False
    assert len(collector.issues) == 1
    collector.add(issue("OMNI-VAL-001"))
    assert collector.has_blocking is True
    summary = collector.summary()
    assert summary[Severity.WARNING.value] == 1
    assert summary[Severity.ERROR.value] == 1
    assert set(summary) == {severity.value for severity in Severity}


# ---------------------------------------------------------------- quantities


def test_units_are_registered_with_positive_factors() -> None:
    assert set(UNITS) >= {"m", "kg", "s", "degC", "degF", "L"}
    assert get_unit("kg").dim == MASS
    assert get_unit("1").dim == DIMENSIONLESS
    with pytest.raises(UnknownUnitError):
        get_unit("furlong")


def test_quantity_converts_through_si_base() -> None:
    length = Quantity.parse("2.5", "km")
    assert length.convert("m").value == Decimal("2500")
    assert length.convert("cm").value == Decimal("250000")
    assert Quantity.parse("1", "lb").convert("kg").value == Decimal("0.45359237")


def test_affine_temperature_conversion() -> None:
    freezing = Quantity.parse("0", "degC")
    assert freezing.convert("K").value == Decimal("273.15")
    fahrenheit = freezing.convert("degF")
    assert abs(fahrenheit.value - Decimal("32")) < Decimal("1e-9")
    assert Quantity.parse("212", "degF").convert("degC").value.quantize(
        Decimal("0.0001")
    ) == Decimal("100.0000")


def test_quantity_arithmetic_respects_dimensions() -> None:
    a = Quantity.parse("2", "kg")
    b = Quantity.parse("500", "g")
    assert (a + b).value == Decimal("2.5")
    assert (a - b).value == Decimal("1.5")
    assert (a * 3).value == Decimal("6")
    assert (a / 4).value == Decimal("0.5")
    assert a == Quantity.parse("2000", "g")
    assert len({a, Quantity.parse("2000", "g")}) == 1
    assert "kg" in str(a)
    with pytest.raises(OmniError):
        _ = a + Quantity.parse("1", "m")


def test_dimension_names_and_combination() -> None:
    assert Dimension.name(MASS) == "mass^1"
    assert Dimension.name(DIMENSIONLESS) == "dimensionless"
    combined = Dimension.combine(MASS, MASS)
    assert combined == (0, 2, 0, 0, 0, 0, 0)
    assert Dimension.combine(MASS, MASS, sign=-1) == DIMENSIONLESS


# ---------------------------------------------------------------- text


def test_script_and_direction_detection() -> None:
    arabic = "\u0623\u062d\u0645\u062f"
    latin = "Ahmed"
    assert detect_script(arabic) is Script.ARABIC
    assert detect_script(latin) is Script.LATIN
    assert detect_script(f"{arabic} {latin}") is Script.MIXED
    assert detect_script("   ") is Script.EMPTY
    assert detect_script("12345") is Script.OTHER
    assert detect_direction(arabic) is Direction.RTL
    assert detect_direction(latin) is Direction.LTR
    assert detect_direction("12345") is Direction.NEUTRAL


def test_digit_folding_round_trips() -> None:
    arabic_digits = "\u0661\u0662\u0663"
    assert fold_digits(arabic_digits) == "123"
    assert fold_digits("123", DigitSystem.ARABIC_INDIC) == arabic_digits
    assert fold_digits("abc") == "abc"


def test_normalize_text_rejects_unknown_form() -> None:
    assert normalize_text("cafe\u0301") == "caf\u00e9"
    with pytest.raises(OmniError):
        normalize_text("x", form="NFX")


def test_arabic_match_key_folds_variants() -> None:
    first = arabic_match_key("\u0623\u062d\u0645\u062f  \u0645\u062d\u0645\u062f")
    second = arabic_match_key("\u0627\u062d\u0645\u062f \u0645\u062d\u0645\u062f")
    assert first == second
    assert arabic_match_key("  ABC  ") == "abc"


def test_text_value_derives_script_and_direction() -> None:
    value = TextValue("\u0645\u0631\u062d\u0628\u0627 \u0628\u0643")
    assert value.script is Script.ARABIC
    assert value.direction is Direction.RTL
    assert value.length == 8
    assert value.word_count == 2
    assert value.is_empty is False
    assert value.normalized().text == value.text
    assert value.match_key() == arabic_match_key(value.text)
    assert value.to_digits(DigitSystem.LATIN) == value.text
    assert str(value) == value.text
    with pytest.raises(OmniError):
        TextValue("x", language="not a tag")


# ---------------------------------------------------------------- lineage graph


def _node(node_id: str, kind: NodeKind, content_hash: str | None = None) -> LineageNode:
    return LineageNode(
        node_id=node_id,
        kind=kind,
        label=node_id,
        content_hash=content_hash,
        created_at=AWARE,
        engine_version="1.0.0",
    )


def _edge(edge_id: str, source: str, target: str, role: EdgeRole = EdgeRole.INPUT) -> LineageEdge:
    return LineageEdge(edge_id=edge_id, from_node=source, to_node=target, role=role)


def _graph() -> LineageGraph:
    graph = LineageGraph()
    graph.add_node(_node("src", NodeKind.SOURCE, HASH_A))
    graph.add_node(_node("op1", NodeKind.OPERATION))
    graph.add_node(_node("out", NodeKind.DATASET, HASH_B))
    graph.add_edge(_edge("e1", "src", "op1"))
    graph.add_edge(_edge("e2", "op1", "out", EdgeRole.OUTPUT))
    return graph


def test_graph_counts_and_lookups() -> None:
    graph = _graph()
    assert graph.node_count == 3
    assert graph.edge_count == 2
    assert graph.has("src") is True
    assert graph.has("missing") is False
    assert graph.node("out").kind is NodeKind.DATASET
    with pytest.raises(OmniError):
        graph.node("missing")


def test_graph_traverses_ancestors_and_descendants() -> None:
    graph = _graph()
    assert sorted(node.node_id for node in graph.ancestors("out")) == ["op1", "src"]
    assert sorted(node.node_id for node in graph.descendants("src")) == ["op1", "out"]
    assert [node.node_id for node in graph.sources_of("out")] == ["src"]
    steps = graph.trace("out")
    assert [step.node.node_id for step in steps] == ["op1", "src"]
    assert [step.depth for step in steps] == [1, 2]


def test_graph_rejects_cycles_unknown_endpoints_and_reuse() -> None:
    graph = _graph()
    with pytest.raises(OmniError) as cycle:
        graph.add_edge(_edge("e3", "out", "src"))
    assert cycle.value.code == "OMNI-DATA-005"
    with pytest.raises(OmniError) as unknown:
        graph.add_edge(_edge("e4", "src", "ghost"))
    assert unknown.value.code == "OMNI-DATA-004"
    with pytest.raises(OmniError) as reused:
        graph.add_node(_node("src", NodeKind.SOURCE, HASH_B))
    assert reused.value.code == "OMNI-DATA-003"
    graph.add_node(_node("src", NodeKind.SOURCE, HASH_A))


def test_graph_accepts_records_and_renders_dot() -> None:
    record = LineageRecord(
        record_id="rec-1",
        nodes=[_node("a", NodeKind.SOURCE, HASH_A), _node("b", NodeKind.DATASET, HASH_B)],
        edges=[_edge("e1", "a", "b")],
    )
    graph = LineageGraph()
    graph.add_record(record)
    assert graph.node_count == 2
    dot = graph.to_dot()
    assert dot.startswith("digraph")
    assert '"a"' in dot
    assert record.content_hash == record.content_hash
