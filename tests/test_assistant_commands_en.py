"""The English command set: what each sentence becomes, step for step.

The English grammar is the same intent catalogue as the Arabic one, so a change
to either language that moves a step shows up here. Kept as its own file because
this is the second half of the assistant's measurement set: a command set that is
counted, not a handful of examples buried in another test.
"""

from __future__ import annotations

import pytest

from omni.assistant import AssistantSettings, plan

ON = AssistantSettings(enabled=True)

ENGLISH_COMMANDS: list[tuple[str, dict[str, object]]] = [
    (
        "filter amount greater than 1000",
        {"name": "filter", "params": {"column": "amount", "operator": "gt", "value": 1000}},
    ),
    (
        "filter total greater than or equal to 99",
        {"name": "filter", "params": {"column": "total", "operator": "ge", "value": 99}},
    ),
    (
        "filter balance less than 10",
        {"name": "filter", "params": {"column": "balance", "operator": "lt", "value": 10}},
    ),
    (
        "filter status not equal to closed",
        {"name": "filter", "params": {"column": "status", "operator": "ne", "value": "closed"}},
    ),
    ("first 10 rows", {"name": "head", "params": {"n": 10}}),
    (
        "select columns date, amount",
        {"name": "select", "params": {"columns": ["date", "amount"]}},
    ),
    (
        "sort by amount descending",
        {"name": "sort_by", "params": {"keys": [{"column": "amount", "descending": True}]}},
    ),
    (
        "group by customer and sum amount",
        {
            "name": "group_by",
            "params": {"keys": ["customer"], "measures": {"amount_sum": "amount"}},
        },
    ),
]


@pytest.mark.parametrize(
    ("command", "expected"), ENGLISH_COMMANDS, ids=[c[0] for c in ENGLISH_COMMANDS]
)
def test_english_command_becomes_the_expected_step(command: str, expected: dict) -> None:
    """Each English sentence produces exactly one step, with these parameters."""
    produced = plan(command, settings=ON).to_operation_log()[0]
    assert produced["name"] == expected["name"]
    params = dict(produced["params"])
    params.pop("value_text", None)
    assert params == dict(expected["params"])


def test_a_symbolic_comparison_is_read_as_the_same_operator() -> None:
    """>= and "greater than or equal to" plan the same step."""
    symbolic = plan("filter amount >= 50", settings=ON).to_operation_log()[0]["params"]
    words = plan("filter amount greater than or equal to 50", settings=ON)
    assert symbolic["operator"] == "ge"
    assert symbolic["operator"] == words.to_operation_log()[0]["params"]["operator"]
