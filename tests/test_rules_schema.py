"""Tests for the rule pack schema: the guarantees that stop invented rules."""

from __future__ import annotations

import copy
import json
from datetime import date
from pathlib import Path
from typing import Any

import pytest
import yaml
from pydantic import ValidationError
from tests.factories import rule_pack

from omni.rules.loader import RulePackError, load_rule_pack, validate_rule_pack
from omni.rules.models import Expression, RulePack


def _payload() -> dict[str, Any]:
    return rule_pack().model_dump(mode="json")


def test_valid_pack_round_trips_and_hashes() -> None:
    pack = rule_pack()
    assert pack.content_hash == rule_pack().content_hash
    reparsed = RulePack.model_validate(pack.model_dump(mode="json"))
    assert reparsed.content_hash == pack.content_hash


def test_rule_without_source_is_rejected() -> None:
    payload = _payload()
    payload["rules"][0]["source_refs"] = []
    with pytest.raises(ValidationError):
        RulePack.model_validate(payload)


def test_rule_citing_unknown_source_is_rejected() -> None:
    payload = _payload()
    payload["rules"][0]["source_refs"] = ["does-not-exist"]
    with pytest.raises(ValidationError, match="unknown sources"):
        RulePack.model_validate(payload)


def test_source_requires_document_hash() -> None:
    payload = _payload()
    del payload["sources"][0]["document_sha256"]
    with pytest.raises(ValidationError):
        RulePack.model_validate(payload)


def test_unknown_operator_is_rejected() -> None:
    payload = _payload()
    payload["rules"][0]["expression"] = {"op": "exec", "args": [{"const": "x"}]}
    with pytest.raises(ValidationError, match="unknown operator"):
        RulePack.model_validate(payload)


def test_expression_must_have_exactly_one_form() -> None:
    with pytest.raises(ValidationError, match="exactly one of"):
        Expression(op="and", args=[Expression(const=1)], ref="a")


def test_expression_rejects_undeclared_input() -> None:
    payload = _payload()
    payload["rules"][0]["expression"] = {
        "op": "gt",
        "args": [{"ref": "invoice.secret"}, {"const": "0"}],
    }
    with pytest.raises(ValidationError, match="undeclared inputs"):
        RulePack.model_validate(payload)


def test_expression_rejects_unused_input() -> None:
    payload = _payload()
    payload["rules"][0]["inputs"].append(
        {
            "name": "invoice.currency",
            "dtype": "text",
            "description_ar": "العملة",
            "description_en": "Currency",
        }
    )
    with pytest.raises(ValidationError, match="never read"):
        RulePack.model_validate(payload)


def test_rule_without_tests_is_rejected() -> None:
    payload = _payload()
    payload["rules"][0]["tests"] = []
    with pytest.raises(ValidationError):
        RulePack.model_validate(payload)


def test_test_case_must_cover_inputs() -> None:
    payload = _payload()
    payload["rules"][0]["tests"][0]["given"] = {}
    with pytest.raises(ValidationError):
        RulePack.model_validate(payload)


def test_rule_outside_pack_window_is_rejected() -> None:
    payload = _payload()
    payload["window"]["effective_from"] = "2027-01-01"
    with pytest.raises(ValidationError, match="before the pack window"):
        RulePack.model_validate(payload)


def test_rule_jurisdiction_must_match_pack() -> None:
    payload = _payload()
    payload["rules"][0]["jurisdiction"]["country_code"] = "SA"
    with pytest.raises(ValidationError, match="jurisdiction"):
        RulePack.model_validate(payload)


def test_duplicate_rule_ids_are_rejected() -> None:
    payload = _payload()
    payload["rules"].append(copy.deepcopy(payload["rules"][0]))
    with pytest.raises(ValidationError, match="unique"):
        RulePack.model_validate(payload)


def test_inverted_window_is_rejected() -> None:
    payload = _payload()
    payload["window"]["effective_to"] = "2025-01-01"
    with pytest.raises(ValidationError, match="effective_to"):
        RulePack.model_validate(payload)


def test_rule_id_shape_is_enforced() -> None:
    payload = _payload()
    payload["rules"][0]["rule_id"] = "lower-case"
    with pytest.raises(ValidationError, match="rule_id"):
        RulePack.model_validate(payload)


def test_version_must_be_semver() -> None:
    payload = _payload()
    payload["version"] = "v1"
    with pytest.raises(ValidationError):
        RulePack.model_validate(payload)


def test_loader_reports_every_problem() -> None:
    payload = _payload()
    payload["rules"][0]["source_refs"] = []
    payload["version"] = "one"
    with pytest.raises(RulePackError) as excinfo:
        validate_rule_pack(payload, source_name="inline")
    assert "problem(s)" in str(excinfo.value)
    assert "inline" in str(excinfo.value)


def test_loader_reads_yaml_and_json(tmp_path: Path) -> None:
    payload = _payload()
    json_path = tmp_path / "pack.json"
    json_path.write_text(json.dumps(payload), encoding="utf-8")
    yaml_path = tmp_path / "pack.yaml"
    yaml_path.write_text(yaml.safe_dump(payload, allow_unicode=True), encoding="utf-8")
    assert load_rule_pack(json_path).content_hash == load_rule_pack(yaml_path).content_hash


def test_loader_rejects_unsupported_extension(tmp_path: Path) -> None:
    path = tmp_path / "pack.txt"
    path.write_text("{}", encoding="utf-8")
    with pytest.raises(RulePackError, match="unsupported"):
        load_rule_pack(path)


def test_loader_rejects_missing_file(tmp_path: Path) -> None:
    with pytest.raises(RulePackError, match="cannot read"):
        load_rule_pack(tmp_path / "nope.json")


def test_effective_window_covers() -> None:
    pack = rule_pack()
    assert pack.window.covers(date(2026, 6, 1))
    assert not pack.window.covers(date(2025, 12, 31))
