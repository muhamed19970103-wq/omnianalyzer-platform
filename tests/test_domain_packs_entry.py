"""The domain packs are loaded by a real entry point, not only by a test.

The registry names six packs and imports their modules on request. Naming is not
loading, so these tests follow the load from the two surfaces that actually run:
the ``omni packs`` command, and the desktop composition root's start-up hook.
"""

from __future__ import annotations

import ast
import json
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from omni import domain
from omni.cli.main import app
from omni.domain import loader

ROOT = Path(__file__).resolve().parents[1]
DESKTOP = ROOT / "src" / "omni" / "desktop.py"
runner = CliRunner()


@pytest.fixture(autouse=True)
def _fresh_load() -> None:
    loader.reset()


def _called(func: ast.AST) -> str:
    """The plain name of a call target: ``log_startup`` or ``loader.summary``."""
    if isinstance(func, ast.Name):
        return func.id
    if isinstance(func, ast.Attribute):
        return func.attr
    return ""


def _calls_in(tree: ast.Module, function: str) -> list[str]:
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == function:
            return [_called(call.func) for call in ast.walk(node) if isinstance(call, ast.Call)]
    return []


def test_the_packs_command_loads_every_pack() -> None:
    result = runner.invoke(app, ["packs"])
    assert result.exit_code == 0, result.output
    counts: dict[str, Any] = json.loads(result.stdout)["domain"]
    assert counts["loaded"] is True
    assert counts["packs"] == 6
    assert counts["packs_whole"] == 6
    assert counts["modules"] == counts["modules_loaded"]
    assert counts["missing"] == {}
    assert [pack["pack_id"] for pack in counts["by_pack"]] == list(domain.names())


def test_the_cli_entry_point_calls_the_loader(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[int] = []
    real = loader.load_all

    def spy(*args: Any, **kwargs: Any) -> Any:
        calls.append(1)
        return real(*args, **kwargs)

    monkeypatch.setattr(loader, "load_all", spy)
    result = runner.invoke(app, ["packs"])
    assert result.exit_code == 0, result.output
    assert calls, "the command must go through the loader, not read the registry itself"
    assert loader.loaded() is not None


def test_every_pack_module_actually_imports() -> None:
    packs = loader.load_all(force=True)
    assert [pack.pack_id for pack in packs] == list(domain.names())
    assert [module for pack in packs for module in pack.missing] == []
    assert all(pack.whole for pack in packs)


def test_a_missing_module_is_reported_not_hidden(monkeypatch: pytest.MonkeyPatch) -> None:
    broken = replace(domain.PACKS[0], modules=(*domain.PACKS[0].modules, "omni.no_such_module"))
    monkeypatch.setattr(loader, "PACKS", (broken,))
    packs = loader.load_all(force=True)
    assert packs[0].missing == ("omni.no_such_module",)
    assert packs[0].whole is False
    assert loader.summary()["missing"] == {"audit": ["omni.no_such_module"]}


def test_the_loader_is_idempotent() -> None:
    first = loader.load_all()
    assert loader.load_all() is first
    assert loader.load_all(force=True) is not first


def test_reset_forgets_the_last_load() -> None:
    assert loader.loaded() is None
    loader.load_all()
    assert loader.loaded() is not None
    loader.reset()
    assert loader.loaded() is None


def test_the_desktop_entry_point_loads_the_packs() -> None:
    tree = ast.parse(DESKTOP.read_text(encoding="utf-8"))
    assert "_load_packs_at_startup" in _calls_in(tree, "_run")
    hook = _calls_in(tree, "_load_packs_at_startup")
    assert "summary" in hook, "the hook must read the loader's counts"
    assert "log_startup" in hook, "the counts must reach the startup log"


def test_the_count_is_the_registry_count() -> None:
    counts = loader.summary()
    assert counts["packs"] == len(domain.PACKS)
    assert counts["modules"] == sum(len(pack.modules) for pack in domain.PACKS)
