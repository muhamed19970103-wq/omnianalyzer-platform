"""Tests for JSON Schema export: valid drafts, conformance, drift detection."""

from __future__ import annotations

import json
from pathlib import Path

import jsonschema
import pytest
from tests.factories import chart_spec, lineage_record, provenance, rule_pack, source_ref

from omni.schema_export import REGISTRY, build_schema, export_all, find_drift, main, render

REPO_ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("name", sorted(REGISTRY))
def test_schema_is_a_valid_2020_12_document(name: str) -> None:
    schema = build_schema(name)
    jsonschema.Draft202012Validator.check_schema(schema)
    assert schema["$id"].endswith(f"/{name}.schema.json")
    assert schema["$schema"] == "https://json-schema.org/draft/2020-12/schema"


@pytest.mark.parametrize(
    ("name", "factory"),
    [
        ("provenance", provenance),
        ("source-ref", source_ref),
        ("lineage-record", lineage_record),
        ("rule-pack", rule_pack),
        ("chart-spec", chart_spec),
    ],
)
def test_factory_instances_conform_to_the_exported_schema(name: str, factory: object) -> None:
    schema = build_schema(name)
    instance = factory()  # type: ignore[operator]
    jsonschema.validate(instance.model_dump(mode="json"), schema)


def test_exported_schema_rejects_a_missing_required_field() -> None:
    schema = build_schema("source-ref")
    payload = source_ref().model_dump(mode="json")
    del payload["sha256"]
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(payload, schema)


def test_committed_schemas_do_not_drift() -> None:
    problems = find_drift(REPO_ROOT / "schemas")
    assert problems == [], problems


def test_export_writes_and_check_passes(tmp_path: Path) -> None:
    written = export_all(tmp_path)
    assert len(written) == len(REGISTRY)
    assert main(["--out", str(tmp_path), "--check"]) == 0


def test_check_detects_drift(tmp_path: Path) -> None:
    export_all(tmp_path)
    target = tmp_path / "chart-spec.schema.json"
    target.write_text("{}\n", encoding="utf-8")
    assert main(["--out", str(tmp_path), "--check"]) == 1


def test_render_is_stable() -> None:
    first = render(build_schema("provenance"))
    second = render(build_schema("provenance"))
    assert first == second
    assert json.loads(first)["title"] == "Provenance"
