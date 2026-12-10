"""Running one plugin call out of process, with a clock on it."""

from __future__ import annotations

import json
import os
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from omni.core.frozen import PLUGIN_WORKER_FLAG, worker_command
from omni.plugins.manifest import PluginManifest

DEFAULT_TIMEOUT_S = 30.0
#: The module the plugin child runs, from source.
PLUGIN_WORKER_MODULE = "omni.plugins.worker"


@dataclass(frozen=True)
class PluginResult:
    """What the host knows after the child process is gone."""

    ok: bool
    value: Any = None
    error: str = ""
    exit_code: int = 0
    timed_out: bool = False


@dataclass(frozen=True)
class PluginFailure(Exception):  # noqa: N818 - the failure is the plugin's, not an error type
    """A plugin call that never produced an answer the host can use."""

    reason: str

    def __str__(self) -> str:
        """The reason, as the caller reads it."""
        return self.reason


def _package_root() -> Path:
    """The folder that has to be on ``PYTHONPATH`` for the child to import omni."""
    return Path(__file__).resolve().parents[2]


def run_in_sandbox(
    manifest: PluginManifest,
    payload: dict[str, Any] | None = None,
    timeout_s: float = DEFAULT_TIMEOUT_S,
) -> PluginResult:
    """Run the plugin's one call in its own interpreter and report what happened.

    The child is killed when the clock runs out. A plugin cannot import into the
    host, cannot touch its objects and cannot take it down: the worst it can do is
    return a failure the caller reads. Grandchildren are the open gap: without a
    Windows Job Object a plugin that spawns its own children can outlive the kill.
    """
    entry = manifest.directory / manifest.entry
    request = json.dumps(
        {"entry": str(entry), "callable": manifest.callable_name, "payload": payload or {}},
        ensure_ascii=False,
    )
    environment = dict(os.environ)
    environment["PYTHONPATH"] = str(_package_root())
    try:
        finished = subprocess.run(  # noqa: S603 - the command is this package's own worker
            worker_command(PLUGIN_WORKER_FLAG, PLUGIN_WORKER_MODULE),
            input=request,
            capture_output=True,
            text=True,
            timeout=timeout_s,
            env=environment,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return PluginResult(
            ok=False,
            error=f"plugin {manifest.plugin_id} did not answer within {timeout_s:g}s",
            timed_out=True,
        )
    if finished.returncode != 0:
        tail = " / ".join((finished.stderr or "").strip().splitlines()[-3:])
        return PluginResult(
            ok=False,
            error=f"plugin {manifest.plugin_id} exited with {finished.returncode}: {tail}",
            exit_code=finished.returncode,
        )
    try:
        answer: Any = json.loads(finished.stdout)
    except json.JSONDecodeError:
        return PluginResult(ok=False, error=f"plugin {manifest.plugin_id} wrote no JSON answer")
    if not isinstance(answer, dict):
        return PluginResult(ok=False, error="plugin answer must be a JSON object")
    if answer.get("ok"):
        return PluginResult(ok=True, value=answer.get("value"), exit_code=0)
    return PluginResult(ok=False, error=str(answer.get("error", "plugin refused")), exit_code=0)
