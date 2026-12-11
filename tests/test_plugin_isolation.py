"""The plugin boundary: what it enforces, and what it says it does not.

A6 asks for an out-of-process boundary with explicit limits on network, files,
memory and time, and for a written statement of what the boundary does not
protect against. These tests hold both halves: the limits that are applied are
read back from inside the child, and the ones that are not applied are read off
the module's own declaration, so a claim cannot quietly grow into a wall that is
not there.
"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

import pytest

from omni.plugins import sdk
from omni.plugins.limits import (
    ADDRESS_SPACE,
    CHILD_PROCESSES,
    DEFAULT_LIMITS,
    POSIX_LIMITS,
    PluginLimits,
    WindowsJob,
    child_environment,
    enforced,
    not_enforced,
    report,
)
from omni.plugins.manifest import parse_manifest
from omni.plugins.sandbox import PluginResult, run_in_sandbox


def plugin(tmp_path: Path, body: str, name: str = "probe") -> Path:
    """One plugin folder whose ``run`` is ``body``."""
    folder = tmp_path / name
    folder.mkdir(parents=True)
    manifest = {
        "id": name,
        "name": name.title(),
        "version": "1.0.0",
        "sdk_version": sdk.SDK_VERSION,
        "kind": "analyzer",
        "entry": "plugin.py",
    }
    (folder / "plugin.json").write_text(json.dumps(manifest), encoding="utf-8")
    (folder / "plugin.py").write_text(body, encoding="utf-8")
    return folder


def call(
    folder: Path,
    payload: dict[str, object] | None = None,
    timeout_s: float = 30.0,
    limits: PluginLimits = DEFAULT_LIMITS,
) -> PluginResult:
    """Run the plugin in ``folder`` under ``limits``."""
    return run_in_sandbox(
        parse_manifest(folder / "plugin.json"), payload, timeout_s=timeout_s, limits=limits
    )


#: Windows job objects expose two of the five limits this file asserts. The
#: product's own Windows limits are covered by tests/test_plugins_sandbox.py;
#: this file checks the POSIX sandbox, so it is skipped there with the reason
#: and the defect that records the gap (DF-42).
POSIX_ONLY = pytest.mark.skipif(
    sys.platform == "win32",
    reason="POSIX limits only: Windows enforces address-space and child-processes (DF-42)",
)


@POSIX_ONLY
def test_the_declared_limits_are_the_ones_the_platform_enforces() -> None:
    """The enforced set is the POSIX set here, and the gaps are named, not implied."""
    assert enforced() == POSIX_LIMITS
    assert ADDRESS_SPACE in enforced()
    assert CHILD_PROCESSES not in enforced()  # a POSIX run has no job object
    gaps = " ".join(not_enforced())
    for name in ("network", "reads", "writes", "wall-clock", "devices"):
        assert name in gaps


def test_a_report_names_both_the_limits_and_the_gaps() -> None:
    """What a caller can print about one call: the ceilings and what is missing."""
    described = report()
    assert described["limits"]["memory_bytes"] == DEFAULT_LIMITS.memory_bytes
    assert "network" in " ".join(described["not_enforced"])
    assert described["enforced"] == list(enforced())


def test_a_limit_that_is_not_a_positive_number_is_refused() -> None:
    """A ceiling of zero would be a plugin that cannot start, not a stricter one."""
    with pytest.raises(ValueError, match="memory_bytes"):
        PluginLimits(memory_bytes=0)
    with pytest.raises(ValueError, match="cpu_seconds"):
        PluginLimits(cpu_seconds=-1)


def test_the_child_does_not_inherit_the_hosts_secrets(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A plugin is someone else's code, so the host's environment does not travel."""
    monkeypatch.setenv("OMNI_TEST_SECRET", "s3cr3t-value")
    folder = plugin(
        tmp_path,
        "import os\n\ndef run(payload):\n    return {'keys': sorted(os.environ)}\n",
    )
    result = call(folder)
    assert result.ok is True, result.error
    keys = result.value["keys"]
    assert "OMNI_TEST_SECRET" not in keys
    assert "PATH" in keys


def test_the_child_runs_in_a_folder_of_its_own(tmp_path: Path) -> None:
    """A relative write lands in the scratch folder, not in the application's tree."""
    folder = plugin(
        tmp_path,
        "import os\n\ndef run(payload):\n    return {'cwd': os.getcwd()}\n",
    )
    result = call(folder)
    assert result.ok is True, result.error
    assert "omni-plugin-" in result.value["cwd"]


def test_a_plugin_cannot_allocate_past_the_memory_ceiling(tmp_path: Path) -> None:
    """The address-space ceiling is enforced by the kernel, not by the plugin."""
    folder = plugin(
        tmp_path,
        "def run(payload):\n"
        "    data = bytearray(2 * 1024 * 1024 * 1024)\n"
        "    return {'bytes': len(data)}\n",
    )
    result = call(folder, limits=PluginLimits(memory_bytes=256 * 1024 * 1024))
    assert result.ok is False
    assert "MemoryError" in result.error


@POSIX_ONLY
def test_a_plugin_cannot_write_a_file_past_the_ceiling(tmp_path: Path) -> None:
    """A plugin that writes a huge file is stopped by the file-size ceiling."""
    folder = plugin(
        tmp_path,
        "def run(payload):\n"
        "    with open('big.bin', 'wb') as handle:\n"
        "        handle.write(b'x' * 10_000_000)\n"
        "    return {'written': True}\n",
    )
    result = call(folder, limits=PluginLimits(file_bytes=1024 * 1024))
    assert result.ok is False


@pytest.mark.skipif(sys.platform == "win32", reason="the process group is a POSIX mechanism")
def test_a_timed_out_plugin_takes_its_grandchildren_with_it(tmp_path: Path) -> None:
    """A plugin that spawns a helper cannot leave the helper running after it."""
    marker = tmp_path / "grandchild-survived.txt"
    body = (
        "import subprocess\n"
        "import sys\n"
        "import time\n"
        "\n"
        "def run(payload):\n"
        "    subprocess.Popen([\n"
        "        sys.executable,\n"
        "        '-c',\n"
        f"        \"import time; time.sleep(3); open({str(marker)!r}, 'w').write('alive')\",\n"
        "    ])\n"
        "    time.sleep(30)\n"
        "    return {'finished': True}\n"
    )
    folder = plugin(tmp_path, body)
    started = time.monotonic()
    result = call(folder, timeout_s=1.0)
    assert result.timed_out is True
    assert time.monotonic() - started < 15
    time.sleep(4)
    assert not marker.exists(), "the plugin's grandchild outlived the kill"


@POSIX_ONLY
def test_a_result_says_which_limits_were_in_force(tmp_path: Path) -> None:
    """A caller that reports a plugin result can say which walls were up."""
    folder = plugin(tmp_path, "def run(payload):\n    return {'ok': True}\n")
    result = call(folder)
    assert result.ok is True, result.error
    assert result.limits == POSIX_LIMITS


def test_a_job_object_is_refused_where_windows_does_not_exist() -> None:
    """The Windows boundary cannot be half-created on POSIX; it raises instead."""
    if sys.platform == "win32":  # pragma: no cover - the Windows side is unverified here
        pytest.skip("this machine is the platform the job object is for")
    with pytest.raises(RuntimeError, match="Windows"):
        WindowsJob()


def test_the_child_environment_is_a_short_allowlist() -> None:
    """The allowlist is read from the module, so a new variable is a visible change."""
    environment = child_environment()
    assert "PYTHONPATH" not in environment  # the sandbox adds that one itself
    assert environment["PYTHONNOUSERSITE"] == "1"
    assert all(name in os.environ or name.startswith("PYTHON") for name in environment)


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX resource limits only")
def test_the_child_reports_its_own_ceilings(tmp_path: Path) -> None:
    """The ceilings are visible from inside the child, so they can be asserted."""
    body = (
        "import resource\n"
        "\n"
        "def run(payload):\n"
        "    return {\n"
        "        'as': resource.getrlimit(resource.RLIMIT_AS)[0],\n"
        "        'cpu': resource.getrlimit(resource.RLIMIT_CPU)[0],\n"
        "        'fsize': resource.getrlimit(resource.RLIMIT_FSIZE)[0],\n"
        "    }\n"
    )
    folder = plugin(tmp_path, body)
    limits = PluginLimits(
        memory_bytes=384 * 1024 * 1024,
        cpu_seconds=7,
        file_bytes=2 * 1024 * 1024,
    )
    result = call(folder, limits=limits)
    assert result.ok is True, result.error
    assert result.value["as"] == limits.memory_bytes
    assert result.value["cpu"] == limits.cpu_seconds
    assert result.value["fsize"] == limits.file_bytes


@POSIX_ONLY
def test_a_process_the_plugin_starts_cannot_see_the_hosts_token(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The environment is scrubbed for the child and for anything it starts."""
    body = (
        "import os\n"
        "import subprocess\n"
        "import sys\n"
        "\n"
        "def run(payload):\n"
        "    out = subprocess.run(\n"
        "        [sys.executable, '-c', 'import os; print(\"OMNI_TEST_TOKEN\" in os.environ)'],\n"
        "        capture_output=True,\n"
        "        text=True,\n"
        "    )\n"
        "    return {'seen': out.stdout.strip(), 'direct': 'OMNI_TEST_TOKEN' in os.environ}\n"
    )
    monkeypatch.setenv("OMNI_TEST_TOKEN", "tok_live_123")
    folder = plugin(tmp_path, body)
    result = call(folder)
    assert result.ok is True, result.error
    assert result.value["direct"] is False
    assert result.value["seen"] == "False"
