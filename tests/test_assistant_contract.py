"""The assistant's contract: off by default, offline, and never an executor.

ADDENDUM A / A7 asks for a module that is opt-in, fully offline, shows its steps
for review, never executes without confirmation and makes no external calls. Each
of those is a claim about the code, so each one is a test here rather than a
sentence in a document: the switch defaults off, the package imports no network
module, planning still works with sockets closed, there is no execute entry point
to call, and an unknown sentence is refused instead of approximated.
"""

from __future__ import annotations

import ast
import socket
from pathlib import Path

import pytest

from omni.assistant import (
    AssistantDisabledError,
    AssistantSettings,
    CommandNotUnderstoodError,
    CommandPlan,
    PlannedStep,
    plan,
)
from omni.dataset.frame import OPERATIONS

PACKAGE = Path(__file__).resolve().parents[1] / "src" / "omni" / "assistant"
ON = AssistantSettings(enabled=True)

#: Modules a fully offline planner must never import.
NETWORK_MODULES = frozenset(
    {
        "socket",
        "ssl",
        "urllib",
        "http",
        "requests",
        "httpx",
        "ftplib",
        "smtplib",
        "telnetlib",
        "xmlrpc",
        "aiohttp",
        "websockets",
    }
)


def _imported_roots(tree: ast.Module) -> set[str]:
    """Top-level module names imported by one parsed file."""
    roots: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            roots.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            roots.add(node.module.split(".")[0])
    return roots


def test_the_assistant_is_off_when_nothing_says_otherwise() -> None:
    """No settings means off, and the refusal carries its own code."""
    with pytest.raises(AssistantDisabledError) as caught:
        plan("first 10 rows")
    assert caught.value.code == "OMNI-ASSIST-001"


def test_an_explicit_none_is_off_too() -> None:
    """Passing None is not permission: the default is off."""
    with pytest.raises(AssistantDisabledError):
        plan("first 10 rows", settings=None)


def test_switching_it_on_plans_without_touching_anything() -> None:
    """The switch is the only gate, and the plan is data."""
    result = plan("first 10 rows", settings=ON)
    assert isinstance(result, CommandPlan)
    assert result.to_operation_log() == [{"name": "head", "params": {"n": 10}}]


@pytest.mark.parametrize("forbidden", ["execute", "run", "apply", "commit", "write"])
def test_the_plan_has_no_execution_entry_point(forbidden: str) -> None:
    """A reviewer cannot accidentally run the plan: there is nothing to call."""
    assert not hasattr(CommandPlan, forbidden)
    assert not hasattr(PlannedStep, forbidden)


def test_the_package_imports_no_network_module() -> None:
    """Every module of the package is scanned, not just the one that plans."""
    offenders: dict[str, list[str]] = {}
    for path in sorted(PACKAGE.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        found = sorted(_imported_roots(tree) & NETWORK_MODULES)
        if found:
            offenders[path.name] = found
    assert not offenders, f"network imports in the assistant: {offenders}"


def test_planning_still_works_with_sockets_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    """With the socket layer refusing every call, a plan is still produced."""

    def refuse(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("the assistant opened a socket")

    monkeypatch.setattr(socket, "socket", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)
    result = plan("filter amount greater than 10", settings=ON)
    assert result.to_operation_log()[0]["name"] == "filter"


def test_every_planned_operation_is_one_the_engine_knows() -> None:
    """A plan can only name operations the dataset layer implements."""
    known = {*OPERATIONS, "join"}
    commands = (
        "filter amount greater than 10",
        "select columns a, b",
        "first 5 rows",
        "sort by amount descending",
        "group by customer and sum amount",
    )
    for command in commands:
        for step in plan(command, settings=ON).to_operation_log():
            assert step["name"] in known


def test_an_unknown_sentence_is_refused_not_guessed() -> None:
    """A sentence outside the grammar raises, and the refusal lists what works."""
    with pytest.raises(CommandNotUnderstoodError) as caught:
        plan("اعمللي تقرير ضريبة القيمة المضافة", settings=ON)
    assert caught.value.code == "OMNI-ASSIST-002"
    assert "filter" in str(caught.value)


def test_the_same_sentence_plans_the_same_steps() -> None:
    """Determinism: the review a person gave still describes what runs."""
    command = "صفّي amount أكبر من 1000"
    first = plan(command, settings=ON)
    second = plan(command, settings=ON)
    assert first.to_operation_log() == second.to_operation_log()
    assert first.render_ar() == second.render_ar()
