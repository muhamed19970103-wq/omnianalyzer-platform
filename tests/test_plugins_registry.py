"""The registry: grouping by extension point, and one way in."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from omni.plugins.manifest import ManifestError, PluginKind, parse_manifest
from omni.plugins.registry import PluginRegistry
from omni.plugins.sandbox import PluginFailure


def plugin(root: Path, name: str, kind: str = "analyzer", plugin_id: str = "") -> Path:
    """One plugin folder that echoes its payload back."""
    folder = root / name
    folder.mkdir(parents=True)
    (folder / "plugin.json").write_text(
        json.dumps(
            {
                "id": plugin_id or name,
                "name": name.title(),
                "version": "1.0.0",
                "sdk_version": 1,
                "kind": kind,
                "entry": "plugin.py",
            }
        ),
        encoding="utf-8",
    )
    (folder / "plugin.py").write_text(
        f'def run(payload):\n    return {{"from": "{name}", "got": payload}}\n', encoding="utf-8"
    )
    return folder


def test_plugins_are_grouped_by_extension_point(tmp_path: Path) -> None:
    plugin(tmp_path, "clean", kind="analyzer")
    plugin(tmp_path, "pdf", kind="format")
    registry, refused = PluginRegistry.from_directory(tmp_path)
    assert refused == ()
    assert len(registry) == 2
    assert [item.plugin_id for item in registry.of_kind(PluginKind.FORMAT)] == ["pdf"]
    assert [item.plugin_id for item in registry.of_kind(PluginKind.ANALYZER)] == ["clean"]
    assert registry.of_kind(PluginKind.CHART_TYPE) == ()
    assert set(registry.kinds()) == {PluginKind.FORMAT, PluginKind.ANALYZER}


def test_calling_a_plugin_runs_it_out_of_process(tmp_path: Path) -> None:
    plugin(tmp_path, "clean")
    registry, _ = PluginRegistry.from_directory(tmp_path)
    result = registry.call("clean", {"rows": 3})
    assert result.ok is True
    assert result.value == {"from": "clean", "got": {"rows": 3}}


def test_calling_an_unknown_plugin_names_it() -> None:
    registry = PluginRegistry()
    with pytest.raises(PluginFailure) as raised:
        registry.call("ghost")
    assert "ghost" in str(raised.value)


def test_two_plugins_with_one_id_are_refused(tmp_path: Path) -> None:
    first = parse_manifest(
        plugin(tmp_path, "first", kind="analyzer", plugin_id="same") / "plugin.json"
    )
    second = parse_manifest(
        plugin(tmp_path, "second", kind="format", plugin_id="same") / "plugin.json"
    )
    registry = PluginRegistry()
    registry.add(first)
    with pytest.raises(ManifestError) as raised:
        registry.add(second)
    assert "same" in str(raised.value)


def test_a_refused_plugin_is_reported_and_not_registered(tmp_path: Path) -> None:
    plugin(tmp_path, "old")
    folder = tmp_path / "old"
    (folder / "plugin.json").write_text(
        json.dumps(
            {
                "id": "old",
                "name": "Old",
                "version": "0.9.0",
                "sdk_version": 99,
                "kind": "analyzer",
                "entry": "plugin.py",
            }
        ),
        encoding="utf-8",
    )
    registry, refused = PluginRegistry.from_directory(tmp_path)
    assert len(registry) == 0
    assert "needs SDK 99" in refused[0]
