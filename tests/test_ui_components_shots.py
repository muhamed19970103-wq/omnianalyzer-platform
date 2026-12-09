"""The component library's pictures: every part, in both modes, as a real PNG."""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("PySide6")

from omni.ui.components import design

PNG_MAGIC = b"\x89PNG\r\n\x1a\n"

#: The shot names the capture script writes, one per component.
NAMES = ("kpi_strip", "filter_bar", "data_table", "status_badges")


@pytest.mark.slow
def test_every_component_is_captured_in_both_modes(tmp_path: Path) -> None:
    from tests.component_shots import capture  # noqa: PLC0415 - the platform is chosen there

    written = capture(tmp_path)
    assert len(written) == len(NAMES) * len(design.MODES)
    for path in written:
        assert path.is_file(), path
        assert path.stat().st_size > 1_000, f"{path.name} is too small to be a component"
        assert path.read_bytes()[:8] == PNG_MAGIC
    for name in NAMES:
        for mode in design.MODES:
            assert (tmp_path / f"{name}-{mode}.png").is_file()


@pytest.mark.slow
def test_the_strip_is_captured_at_the_design_height(tmp_path: Path) -> None:
    from PIL import Image  # noqa: PLC0415 - only the picture test needs it
    from tests.component_shots import capture  # noqa: PLC0415

    capture(tmp_path)
    with Image.open(tmp_path / "kpi_strip-light.png") as picture:
        assert picture.height == design.metric("kpi_strip_h")
        assert picture.width == 775
