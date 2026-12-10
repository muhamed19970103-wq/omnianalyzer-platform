"""The packaged app has to leave proof that it reached its own code.

A PyInstaller failure dialog is a window, and it answers the mouse, so a check
that only asks "is the process alive" passes on a crash. The program writes a
line the moment it starts and another when the window exists; these tests pin
both lines, and the build setting that stops the bootloader drawing a dialog
instead of letting the app report.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from omni import __version__, desktop

ROOT = Path(__file__).resolve().parents[1]


def _run(arguments: list[str], log: Path) -> subprocess.CompletedProcess[str]:
    environment = dict(os.environ)
    environment["OMNI_STARTUP_LOG"] = str(log)
    environment["QT_QPA_PLATFORM"] = "offscreen"
    return subprocess.run(  # noqa: S603 - our own interpreter running our own module
        [sys.executable, "-m", "omni.desktop", *arguments],
        check=False,
        capture_output=True,
        text=True,
        timeout=300,
        cwd=str(ROOT),
        env=environment,
    )


def test_version_records_the_startup_line(tmp_path: Path) -> None:
    """``--version`` answers, and the log proves the program got that far."""
    log = tmp_path / "startup.log"
    finished = _run(["--version"], log)
    assert finished.returncode == 0
    assert f"OmniAnalyzer {__version__}" in finished.stdout
    text = log.read_text(encoding="utf-8")
    assert "OMNI-STARTUP-OK" in text
    assert "OMNI-STARTUP-FAILED" not in text


def test_check_records_the_window_title(tmp_path: Path) -> None:
    """The window the program builds carries the application's own title."""
    log = tmp_path / "startup.log"
    finished = _run(["--check"], log)
    assert finished.returncode == 0
    assert "window-title=OmniAnalyzer" in log.read_text(encoding="utf-8")


def test_a_failing_startup_is_logged_and_exits_non_zero(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A startup that raises leaves a line and a non-zero exit, not a dialog."""
    log = tmp_path / "startup.log"
    monkeypatch.setenv("OMNI_STARTUP_LOG", str(log))

    def explode(_argv: list[str] | None = None) -> None:
        raise RuntimeError("boom")

    monkeypatch.setattr(desktop, "build_window", explode)
    assert desktop.main(["--check"]) == desktop.EXIT_FAILURE
    text = log.read_text(encoding="utf-8")
    assert "OMNI-STARTUP-FAILED RuntimeError: boom" in text


def test_the_packaged_build_cannot_draw_a_traceback_dialog() -> None:
    """Windowed by default, and with the bootloader's own dialog switched off."""
    spec = (ROOT / "packaging" / "omnianalyzer.spec").read_text(encoding="utf-8")
    assert "disable_windowed_traceback=True" in spec
    # The default is the shipped windowed build; the diagnosis job turns the
    # console on to compare the two, and nothing else may change that default.
    assert 'os.environ.get("OMNI_CONSOLE", "0") == "1"' in spec
