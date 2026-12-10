"""Running one plugin call out of process, under limits the kernel enforces.

The boundary is a process, not a promise. A plugin is imported into a fresh
interpreter that holds nothing of the host's, started with a deadline, an address
space ceiling, a CPU ceiling and a cap on the size of any file it writes, and
handed only the variables it needs in order to start rather than the host's whole
environment. What that does and does not protect against is written down in
``docs/plugin-security.md`` and named in :mod:`omni.plugins.limits`; the short
version is that a plugin can still open a socket and read any file the user can
read, and no report here claims otherwise.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from omni.core.frozen import PLUGIN_WORKER_FLAG, worker_command
from omni.plugins.limits import (
    DEFAULT_LIMITS,
    POSIX_LIMITS,
    WINDOWS,
    WINDOWS_LIMITS,
    PluginLimits,
    WindowsJob,
    child_environment,
    kill_tree,
)
from omni.plugins.manifest import PluginManifest

DEFAULT_TIMEOUT_S = 30.0
#: The module the plugin child runs, from source.
PLUGIN_WORKER_MODULE = "omni.plugins.worker"


@dataclass(frozen=True)
class PluginResult:
    """What the host knows after the child process is gone.

    ``limits`` names the limits that were actually in force for this call, so a
    caller that reports a plugin result can say which walls were up instead of
    assuming all of them were.
    """

    ok: bool
    value: Any = None
    error: str = ""
    exit_code: int = 0
    timed_out: bool = False
    limits: tuple[str, ...] = ()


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


def _environment(scratch: Path) -> dict[str, str]:
    """The child's environment: what it needs to start, and its own folders."""
    environment = child_environment()
    environment["PYTHONPATH"] = str(_package_root())
    # A library that writes a cache writes it into the folder this call deletes,
    # not into the user's profile.
    for name in ("HOME", "TEMP", "TMP", "TMPDIR", "USERPROFILE"):
        environment[name] = str(scratch)
    return environment


def _open_job(limits: PluginLimits) -> WindowsJob | None:
    """A job object for the child on Windows, or ``None`` where there is none."""
    if not WINDOWS:  # pragma: no cover - the POSIX branch
        return None
    try:  # pragma: no cover - Windows only
        return WindowsJob(limits)
    except OSError:  # pragma: no cover - Windows only
        # The call still runs, and its result says which limits were missing.
        return None


def _applied(job: WindowsJob | None) -> tuple[str, ...]:
    """The limits in force for one call, named the way a report names them."""
    if WINDOWS:  # pragma: no cover - Windows only
        return WINDOWS_LIMITS if job is not None else ()
    return POSIX_LIMITS


def run_in_sandbox(
    manifest: PluginManifest,
    payload: dict[str, Any] | None = None,
    timeout_s: float = DEFAULT_TIMEOUT_S,
    limits: PluginLimits = DEFAULT_LIMITS,
) -> PluginResult:
    """Run the plugin's one call in its own interpreter and report what happened.

    The child is killed, with every process it started, when the clock runs out. A
    plugin cannot import into the host, cannot touch its objects and cannot take it
    down: the worst it can do is return a failure the caller reads.
    """
    entry = manifest.directory / manifest.entry
    request = json.dumps(
        {
            "entry": str(entry),
            "callable": manifest.callable_name,
            "payload": payload or {},
            # The ceilings travel with the request: the child applies them to
            # itself before it imports the plugin, so nothing runs without them.
            "limits": limits.to_dict(),
        },
        ensure_ascii=False,
    )
    scratch = Path(tempfile.mkdtemp(prefix="omni-plugin-"))
    job = _open_job(limits)
    try:
        return _call(
            manifest,
            request,
            scratch=scratch,
            timeout_s=timeout_s,
            job=job,
        )
    finally:
        if job is not None:  # pragma: no cover - Windows only
            job.close()
        shutil.rmtree(scratch, ignore_errors=True)


def _call(
    manifest: PluginManifest,
    request: str,
    *,
    scratch: Path,
    timeout_s: float,
    job: WindowsJob | None,
) -> PluginResult:
    """Start the child, wait for it, and turn the outcome into a result."""
    applied = _applied(job)
    try:
        process = subprocess.Popen(  # noqa: S603 - a fixed interpreter and module, no shell
            worker_command(PLUGIN_WORKER_FLAG, PLUGIN_WORKER_MODULE),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            env=_environment(scratch),
            cwd=str(scratch),
            start_new_session=not WINDOWS,
        )
    except OSError as error:
        return PluginResult(
            ok=False,
            error=f"plugin {manifest.plugin_id} could not be started: {error}",
            limits=applied,
        )
    if job is not None:  # pragma: no cover - Windows only
        job.assign(process)
    try:
        stdout, stderr = process.communicate(request, timeout=timeout_s)
    except subprocess.TimeoutExpired:
        kill_tree(process, job)
        process.communicate()
        return PluginResult(
            ok=False,
            error=f"plugin {manifest.plugin_id} did not answer within {timeout_s:g}s",
            timed_out=True,
            limits=applied,
        )
    return _read(manifest, process.returncode, stdout or "", stderr or "", applied)


def _read(
    manifest: PluginManifest,
    returncode: int,
    stdout: str,
    stderr: str,
    applied: tuple[str, ...],
) -> PluginResult:
    """Read what the child wrote, or name why there is nothing usable."""
    if returncode != 0:
        tail = " / ".join(stderr.strip().splitlines()[-3:])
        return PluginResult(
            ok=False,
            error=f"plugin {manifest.plugin_id} exited with {returncode}: {tail}",
            exit_code=returncode,
            limits=applied,
        )
    try:
        answer: Any = json.loads(stdout)
    except json.JSONDecodeError:
        return PluginResult(
            ok=False,
            error=f"plugin {manifest.plugin_id} wrote no JSON answer",
            limits=applied,
        )
    if not isinstance(answer, dict):
        return PluginResult(ok=False, error="plugin answer must be a JSON object", limits=applied)
    if answer.get("ok"):
        return PluginResult(ok=True, value=answer.get("value"), exit_code=0, limits=applied)
    return PluginResult(
        ok=False,
        error=str(answer.get("error", "plugin refused")),
        exit_code=0,
        limits=applied,
    )
