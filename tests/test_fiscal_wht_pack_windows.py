"""The withholding pack must carry its windows, thresholds and closed type set.

Batch 35 follow-up. On the batch-35 tree the eight rules had no `from`, the
Article 70 threshold lived only in an Arabic note, and `payment_type` was free
text, so a payment dated 2010 matched a 2018 rate, a 50-pound fee was withheld
on, and a misspelt type quietly matched nothing.
"""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

import pytest

from omni.fiscal.withholding import (
    PAYMENT_TYPES,
    WithholdingError,
    compute,
    load_rates,
    load_rules,
)

ROOT = Path(__file__).resolve().parents[1]
PACK = ROOT / "config/packs/eg-wht-2026.json"
DECISION_IN_FORCE = "2018-09-01"


def _pack() -> dict:
    return json.loads(PACK.read_text(encoding="utf-8"))


def test_every_withholding_rule_starts_when_the_decision_took_effect() -> None:
    rules = _pack()["withholding_rules"]
    assert len(rules) == 8
    for rule in rules:
        assert rule["from"] == DECISION_IN_FORCE, rule["payment_type"]
        assert rule["to"] is None


def test_the_article_59_threshold_is_a_field_on_every_rule() -> None:
    for rule in _pack()["withholding_rules"]:
        assert rule["threshold"] == "300", rule["payment_type"]
        assert rule["threshold_source_id"] == "eg-income-tax-law-91-2005"
        assert "three hundred" in rule["threshold_citation"]


def test_below_the_statutory_threshold_nothing_is_withheld() -> None:
    rules = load_rules(_pack()["withholding_rules"])
    assert compute("200", rules["services"]) == Decimal("0")
    assert compute("1000", rules["services"]) == Decimal("30.00")


def test_the_article_70_threshold_reaches_compute() -> None:
    rates = load_rates(_pack()["rates"])
    rule = rates["non_commercial_professions"]
    assert rule.threshold == Decimal("100")
    assert compute("50", rule) == Decimal("0")
    assert compute("500", rule) == Decimal("25.00")


def test_the_shipped_pack_uses_only_known_types() -> None:
    rules = load_rules(_pack()["withholding_rules"])
    assert set(rules) == set(PAYMENT_TYPES)


def test_a_misspelt_payment_type_is_refused_with_the_known_types() -> None:
    with pytest.raises(WithholdingError) as excinfo:
        load_rules([{"payment_type": "servcies", "rate": "0.03", "source_id": "s"}])
    message = str(excinfo.value)
    assert "servcies" in message
    assert "services" in message


def test_a_misspelt_rate_kind_is_refused_with_the_known_kinds() -> None:
    with pytest.raises(WithholdingError) as excinfo:
        load_rates([{"kind": "non_commercial_profesion", "rate": "0.05", "source_id": "s"}])
    assert "non_commercial_professions" in str(excinfo.value)


def test_an_unverified_rule_stays_unverified() -> None:
    rules = load_rules(_pack()["withholding_rules"])
    assert all(rule.verified is False for rule in rules.values())
    assert "لم يُختبر" in rules["services"].status_ar
