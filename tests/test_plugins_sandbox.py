"""The plugin contract: a versioned manifest, and a call that cannot take us down."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from omni.plugins import sdk
from omni.plugins.loader import discover, scan
from omni.plugins.manifest import ManifestError, PluginKind, parse_manifest
from omni.plugins.sandbox import run_in_sandbox

BODY = """
def run(payload):
    return {"echo": payload.get("value")}
"""


def plugin(root: Path, name: str = "echo", **overrides: object) -> Path:
    """One plugin folder on disk, with a working ``run`` unless overridden."""
    folder = root / name
    folder.mkdir(parents=True)
    manifest: dict[str, object] = {
        "id": name,
        "name": name.title(),
        "version": "1.0.0",
        "sdk_version": sdk.SDK_VERSION,
        "kind": "analyzer",
        "entry": "plugin.py",
    }
    manifest.update(overrides)
    (folder / "plugin.json").write_text(json.dumps(manifest), encoding="utf-8")
    (folder / "plugin.py").write_text(BODY, encoding="utf-8")
    return folder


def test_a_plugin_answers_the_host(tmp_path: Path) -> None:
    folder = plugin(tmp_path)
    manifest = parse_manifest(folder / "plugin.json")
    result = run_in_sandbox(manifest, {"value": 42})
    assert result.ok is True
    assert result.value == {"echo": 42}
    assert result.exit_code == 0


def test_a_plugin_that_raises_is_data_not_a_crash(tmp_path: Path) -> None:
    folder = plugin(tmp_path)
    (folder / "plugin.py").write_text(
        "def run(payload):\n    raise ValueError('لا يمكن حساب هذا العمود')\n", encoding="utf-8"
    )
    manifest = parse_manifest(folder / "plugin.json")
    result = run_in_sandbox(manifest)
    assert result.ok is False
    assert "ValueError" in result.error
    assert result.exit_code == 0  # the child answered; it did not crash
    assert result.timed_out is False


def test_a_plugin_that_kills_its_process_is_reported_by_exit_code(tmp_path: Path) -> None:
    folder = plugin(tmp_path)
    (folder / "plugin.py").write_text(
        "import os\n\ndef run(payload):\n    os._exit(3)\n", encoding="utf-8"
    )
    manifest = parse_manifest(folder / "plugin.json")
    result = run_in_sandbox(manifest)
    assert result.ok is False
    assert result.exit_code == 3
    assert "exited with 3" in result.error


def test_a_plugin_that_hangs_is_killed_and_reported(tmp_path: Path) -> None:
    folder = plugin(tmp_path)
    (folder / "plugin.py").write_text(
        "import time\n\ndef run(payload):\n    time.sleep(30)\n    return {}\n", encoding="utf-8"
    )
    manifest = parse_manifest(folder / "plugin.json")
    result = run_in_sandbox(manifest, timeout_s=1.0)
    assert result.ok is False
    assert result.timed_out is True
    assert "did not answer within 1s" in result.error


def test_a_manifest_without_a_contract_is_refused(tmp_path: Path) -> None:
    folder = plugin(tmp_path)
    (folder / "plugin.json").write_text(json.dumps({"id": "x"}), encoding="utf-8")
    with pytest.raises(ManifestError) as raised:
        parse_manifest(folder / "plugin.json")
    assert "missing" in str(raised.value)


def test_a_manifest_of_an_unknown_kind_is_refused(tmp_path: Path) -> None:
    folder = plugin(tmp_path, kind="hologram")
    with pytest.raises(ManifestError) as raised:
        parse_manifest(folder / "plugin.json")
    assert "hologram" in str(raised.value)
    assert PluginKind.ANALYZER.value == "analyzer"


def test_a_plugin_from_a_newer_sdk_is_refused_by_name(tmp_path: Path) -> None:
    plugin(tmp_path, name="future", sdk_version=sdk.SDK_VERSION + 1)
    plugin(tmp_path, name="today")
    scanned = scan(tmp_path)
    assert [item.plugin_id for item in scanned.plugins] == ["today"]
    assert len(scanned.refused) == 1
    assert "future" in scanned.refused[0]
    assert "needs SDK" in scanned.refused[0]


def test_discovery_names_a_folder_without_a_manifest(tmp_path: Path) -> None:
    (tmp_path / "empty").mkdir()
    plugin(tmp_path, name="real")
    assert [item.plugin_id for item in discover(tmp_path)] == ["real"]
    assert scan(tmp_path).refused == ("empty: no plugin.json",)


def test_discovery_of_a_missing_folder_is_a_refusal_not_a_crash(tmp_path: Path) -> None:
    scanned = scan(tmp_path / "absent")
    assert scanned.plugins == ()
    assert "is not a folder" in scanned.refused[0]
