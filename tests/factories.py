"""Builders for valid model instances used across the test suite.

Every fixture here is synthetic. The rule pack fixture deliberately uses the
pseudo-jurisdiction ``XX`` and a source titled ``[FIXTURE]`` so that no test data
can be mistaken for a real tax rule.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Any

from omni.lineage.models import EdgeRole, LineageEdge, LineageNode, LineageRecord, NodeKind
from omni.provenance.models import (
    Actor,
    ActorKind,
    CellLocation,
    Confidence,
    ConfidenceBasis,
    Method,
    MethodRecord,
    Provenance,
    SourceKind,
    SourceRef,
)
from omni.rules.models import (
    EffectiveWindow,
    Expression,
    FieldSpec,
    Jurisdiction,
    Rule,
    RulePack,
    RuleSeverity,
    RuleSource,
    RuleTestCase,
)
from omni.viz.models import (
    Axis,
    Channel,
    ChartSpec,
    DataRef,
    FieldRef,
    Integrity,
    MarkType,
)

FIXED_NOW = datetime(2026, 12, 8, 0, 0, tzinfo=UTC)
FAKE_SHA = "0" * 63 + "1"


def source_ref(source_id: str = "src-1", **overrides: Any) -> SourceRef:
    data: dict[str, Any] = {
        "source_id": source_id,
        "kind": SourceKind.FILE,
        "uri": f"file:///data/{source_id}.xlsx",
        "sha256": FAKE_SHA,
        "size_bytes": 1024,
        "mime_type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "captured_at": FIXED_NOW,
    }
    data.update(overrides)
    return SourceRef(**data)


def actor() -> Actor:
    return Actor(kind=ActorKind.SYSTEM, actor_id="system:importer", display_name="Importer")


def cell_location() -> CellLocation:
    return CellLocation(sheet="Sheet1", row=12, column=3, a1="C12", sheet_index=0)


def method(**overrides: Any) -> MethodRecord:
    data: dict[str, Any] = {
        "name": Method.DIRECT_READ,
        "tool": "omni.xlsx",
        "tool_version": "0.1.0",
    }
    data.update(overrides)
    return MethodRecord(**data)


def provenance(**overrides: Any) -> Provenance:
    data: dict[str, Any] = {
        "value_id": "value-1",
        "sources": [source_ref()],
        "location": cell_location(),
        "method": method(),
        "confidence": Confidence(score=1.0, basis=ConfidenceBasis.EXACT),
        "lineage_node_id": "node-1",
        "actor": actor(),
        "created_at": FIXED_NOW,
    }
    data.update(overrides)
    return Provenance(**data)


def lineage_record() -> LineageRecord:
    nodes = [
        LineageNode(
            node_id="node-1",
            kind=NodeKind.SOURCE,
            label="source.xlsx",
            content_hash=FAKE_SHA,
            created_at=FIXED_NOW,
            engine_version="0.1.0",
        ),
        LineageNode(
            node_id="node-2",
            kind=NodeKind.DATASET,
            label="dataset:sales",
            created_at=FIXED_NOW,
            engine_version="0.1.0",
        ),
    ]
    edges = [
        LineageEdge(edge_id="edge-1", from_node="node-1", to_node="node-2", role=EdgeRole.INPUT)
    ]
    return LineageRecord(record_id="record-1", nodes=nodes, edges=edges)


def rule_pack(**overrides: Any) -> RulePack:
    source = RuleSource(
        source_id="fixture-source",
        title="[FIXTURE] Synthetic document used only to test the rule schema",
        publisher="OmniAnalyzer test suite",
        url="https://example.invalid/fixture",
        document_sha256=FAKE_SHA,
        retrieved_at=FIXED_NOW,
        citation="clause 0 (fixture)",
    )
    rule = Rule(
        rule_id="TEST-XX-001",
        name_ar="قاعدة اختبار",
        name_en="Test rule",
        description_ar="قاعدة وهمية تُستخدم لاختبار السكيما فقط وليست قاعدة ضريبية.",
        description_en="Synthetic rule used only to test the schema; it is not a tax rule.",
        severity=RuleSeverity.MEDIUM,
        category="schema-test",
        jurisdiction=Jurisdiction(country_code="XX"),
        window=EffectiveWindow(effective_from=date(2026, 1, 1)),
        source_refs=["fixture-source"],
        inputs=[
            FieldSpec(
                name="invoice.total",
                dtype="money",
                description_ar="إجمالي الفاتورة",
                description_en="Invoice total",
            )
        ],
        expression=Expression(
            op="gt", args=[Expression(ref="invoice.total"), Expression(const="0")]
        ),
        message_ar="الإجمالي يجب أن يكون أكبر من صفر",
        message_en="Total must be greater than zero",
        tests=[
            RuleTestCase(case_id="case-1", given={"invoice.total": "100.00"}, expect_result=True),
            RuleTestCase(case_id="case-2", given={"invoice.total": "0.00"}, expect_result=False),
        ],
    )
    data: dict[str, Any] = {
        "pack_id": "fixture-pack",
        "version": "1.0.0",
        "title_ar": "حزمة اختبار",
        "title_en": "Fixture pack",
        "jurisdiction": Jurisdiction(country_code="XX"),
        "window": EffectiveWindow(effective_from=date(2026, 1, 1)),
        "sources": [source],
        "rules": [rule],
        "created_at": FIXED_NOW,
    }
    data.update(overrides)
    return RulePack(**data)


def chart_spec(**overrides: Any) -> ChartSpec:
    data: dict[str, Any] = {
        "chart_id": "chart-1",
        "title_ar": "المبيعات حسب الشهر",
        "title_en": "Sales by month",
        "mark": MarkType.COLUMN,
        "data": DataRef(
            dataset_id="dataset:sales",
            dataset_hash=FAKE_SHA,
            row_count=12,
            columns=["month", "total"],
        ),
        "encoding": {
            Channel.X: FieldRef(field="month", dtype="text"),
            Channel.Y: FieldRef(field="total", dtype="money"),
        },
        "axes": [
            Axis(channel=Channel.X, title_ar="الشهر", title_en="Month"),
            Axis(channel=Channel.Y, title_ar="الإجمالي", title_en="Total"),
        ],
        "integrity": Integrity(plotted_row_count=12, source_row_count=12),
        "created_at": FIXED_NOW,
        "provenance_node_id": "node-1",
    }
    data.update(overrides)
    return ChartSpec(**data)
