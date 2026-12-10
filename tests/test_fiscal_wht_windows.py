"""A withholding rule must refuse a payment outside its own window.

Batch 39. On the batch-38 tree the pack declared `from: 2018-09-01` on every
rule, but `WithholdingRule` dropped the window on load, so a 2015 payment was
computed with a rate that only took effect in 2018, and nothing said so.
"""

from __future__ import annotations

import json
from datetime import date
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
DECISION_IN_FORCE = date(2018, 9, 1)


def _pack() -> dict:
    return json.loads(PACK.read_text(encoding="utf-8"))


def test_every_rule_carries_the_window_the_pack_declares() -> None:
    rules = load_rules(_pack()["withholding_rules"])
    for rule in rules.values():
        assert rule.effective_from == DECISION_IN_FORCE
        assert rule.effective_to is None


def test_a_payment_before_the_decision_is_refused_by_name() -> None:
    rules = load_rules(_pack()["withholding_rules"])
    with pytest.raises(WithholdingError) as excinfo:
        compute("1000", rules["services"], on=date(2015, 1, 1))
    message = str(excinfo.value)
    assert "services" in message
    assert "2018-09-01" in message


def test_a_payment_inside_the_window_is_computed() -> None:
    rules = load_rules(_pack()["withholding_rules"])
    assert compute("1000", rules["services"], on=DECISION_IN_FORCE) == Decimal("30.00")
    assert compute("1000", rules["services"], on=date(2026, 12, 10)) == Decimal("30.00")


def test_omitting_the_date_keeps_the_old_behaviour() -> None:
    rules = load_rules(_pack()["withholding_rules"])
    assert compute("1000", rules["services"]) == Decimal("30.00")


def test_the_article_70_rate_keeps_its_own_window() -> None:
    rates = load_rates(_pack()["rates"])
    rule = rates["non_commercial_professions"]
    assert rule.effective_from == date(2005, 7, 1)
    assert compute("500", rule, on=date(2006, 1, 1)) == Decimal("25.00")


def test_an_unreadable_window_is_refused() -> None:
    with pytest.raises(WithholdingError, match="unreadable from date"):
        load_rules(
            [
                {
                    "payment_type": "services",
                    "rate": "0.03",
                    "source_id": "s",
                    "citation": "c",
                    "from": "September 2018",
                }
            ]
        )


def test_no_rule_may_exceed_the_statutory_ceiling() -> None:
    pack = _pack()
    ceiling = pack["ceilings"][0]
    assert ceiling["kind"] == "commercial_ceiling"
    max_rate = Decimal(ceiling["max_rate"])
    for rule in pack["withholding_rules"]:
        assert Decimal(rule["rate"]) <= max_rate, rule["payment_type"]


def test_every_known_type_has_a_rule_and_every_rule_a_known_type() -> None:
    rules = load_rules(_pack()["withholding_rules"])
    assert set(rules) == set(PAYMENT_TYPES)
