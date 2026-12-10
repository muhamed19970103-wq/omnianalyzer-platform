"""The Arabic command set: what each sentence becomes, step for step.

This is the assistant's own measurement set, separate from every other test in
the tree: the sentences here are the commands a person types, and the expectation
is the exact operation-log step. A change to the grammar that moves any of these
is a change to what the product promises, so it fails here first.
"""

from __future__ import annotations

import pytest

from omni.assistant import AssistantSettings, plan

ON = AssistantSettings(enabled=True)

ARABIC_COMMANDS: list[tuple[str, dict[str, object]]] = [
    (
        "صفّي الصفوف اللي amount أكبر من 1000",
        {"name": "filter", "params": {"column": "amount", "operator": "gt", "value": 1000}},
    ),
    (
        "فلتر amount أقل من 500",
        {"name": "filter", "params": {"column": "amount", "operator": "lt", "value": 500}},
    ),
    (
        "صفّي total لا يساوي 0",
        {"name": "filter", "params": {"column": "total", "operator": "ne", "value": 0}},
    ),
    (
        "صفّي balance أكبر من أو يساوي 250.5",
        {"name": "filter", "params": {"column": "balance", "operator": "ge", "value": 250.5}},
    ),
    ("أول ٢٥ صفوف", {"name": "head", "params": {"n": 25}}),
    (
        "اختار الأعمدة date، amount",
        {"name": "select", "params": {"columns": ["date", "amount"]}},
    ),
    (
        "رتّب حسب date تصاعدي",
        {"name": "sort_by", "params": {"keys": [{"column": "date", "descending": False}]}},
    ),
    (
        "جمّع حسب customer واجمع amount",
        {
            "name": "group_by",
            "params": {"keys": ["customer"], "measures": {"amount_sum": "amount"}},
        },
    ),
]


@pytest.mark.parametrize(
    ("command", "expected"), ARABIC_COMMANDS, ids=[c[0] for c in ARABIC_COMMANDS]
)
def test_arabic_command_becomes_the_expected_step(command: str, expected: dict) -> None:
    """Each Arabic sentence produces exactly one step, with these parameters."""
    result = plan(command, settings=ON)
    assert len(result.steps) == 1
    produced = result.to_operation_log()[0]
    assert produced["name"] == expected["name"]
    params = dict(produced["params"])
    wanted = dict(expected["params"])
    # The filter carries the digits the person typed beside the cast value, so the
    # review shows exactly what was written; the comparison itself is the value.
    params.pop("value_text", None)
    assert params == wanted


def test_eastern_arabic_digits_are_read_as_numbers() -> None:
    """٢٥ is twenty-five, not a column name."""
    assert plan("أول ٢٥ صفوف", settings=ON).to_operation_log()[0]["params"] == {"n": 25}


def test_filter_keeps_the_digits_that_were_typed() -> None:
    """The plan shows the exact bound the person wrote, beside the cast value."""
    params = plan("صفّي balance أكبر من 250.5", settings=ON).to_operation_log()[0]["params"]
    assert params["value_text"] == "250.5"


def test_arabic_plan_renders_for_review() -> None:
    """The review text names the command, the step, and that nothing ran yet."""
    rendered = plan("صفّي amount أكبر من 1000", settings=ON).render_ar()
    assert "لن تُنفَّذ قبل تأكيدك" in rendered
    assert "amount" in rendered
    assert "أكبر من" in rendered
