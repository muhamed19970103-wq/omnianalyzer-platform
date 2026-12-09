"""The shell's screens can be captured, and what is captured is a real grab."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from scripts.capture_shell import THEMES, capture


@pytest.mark.slow
def test_every_theme_yields_three_readable_screens(tmp_path: Path) -> None:
    written = capture(tmp_path)
    assert len(written) == 3 * len(THEMES)
    for path in written:
        assert path.is_file()
        assert path.stat().st_size > 1_000, f"{path.name} is too small to be a screen"
        assert path.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
