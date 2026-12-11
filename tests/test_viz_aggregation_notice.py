"""The notice that says a chart's numbers are not the rows that came in.

A chart that folded categories, binned points or downsampled a series is still a
true picture of the data, but only if the reader is told. These tests hold the
notice to the one place a reader cannot miss it: inside the frame, next to the
marks it describes.
"""

from __future__ import annotations

from pathlib import Path

import matplotlib
import numpy as np
import pytest
from PIL import Image
from tests.factories import chart_spec

from omni.viz import render
from omni.viz.models import (
    Downsampling,
    Integrity,
    MarkType,
    Transform,
    TransformType,
)

matplotlib.use("Agg")
import matplotlib.pyplot as plt

#: The rows every chart in this file is drawn from.
MONTHS = 12


def _rows() -> list[dict[str, object]]:
    return [
        {"month": f"2026-{index:02d}", "total": float(index * 10)} for index in range(1, MONTHS + 1)
    ]


def _corner_ink(path: Path) -> float:
    """The share of non-background pixels in the top-right corner of the frame."""
    image = np.asarray(Image.open(path).convert("L"), dtype=float)
    height, width = image.shape
    corner = image[int(height * 0.06) : int(height * 0.22), int(width * 0.45) : int(width * 0.97)]
    return float((corner < 250).mean())


def test_the_notice_is_written_inside_the_frame() -> None:
    figure = plt.figure(figsize=(8.0, 4.6))
    axes = figure.add_subplot(111)
    render._draw_integrity_notice(
        axes, "مجمَّع: sum(total) by month", foreground="#1A1A1A", background="#FFFFFF"
    )

    assert len(axes.texts) == 1
    notice = axes.texts[0]
    assert "sum(total)" in notice.get_text()
    assert notice.get_va() == "bottom"
    assert notice.get_ha() == "right"
    assert notice.get_transform() == axes.transAxes
    plt.close(figure)


def _notice_texts(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Every notice the renderer wrote inside a frame, in order."""
    written: list[str] = []
    real = render._draw_integrity_notice

    def recorder(
        axes: object, text: str, *, foreground: str, background: str, side: str = "right"
    ) -> None:
        written.append(text)
        real(axes, text, foreground=foreground, background=background, side=side)

    monkeypatch.setattr(render, "_draw_integrity_notice", recorder)
    return written


def test_a_downsampled_chart_says_so_on_the_chart(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    written = _notice_texts(monkeypatch)
    spec = chart_spec(
        mark=MarkType.LINE,
        transforms=[Transform(type=TransformType.DOWNSAMPLE_LTTB)],
        integrity=Integrity(
            downsampling=Downsampling(method="lttb", target_points=120, source_points=48000),
            plotted_row_count=120,
            source_row_count=48000,
        ),
    )
    result = render.render(spec, _rows(), tmp_path / "down.png", strict=False)

    assert "LTTB" in result.integrity_text
    assert "48,000" in result.integrity_text
    assert len(written) == 1
    assert "LTTB" in written[0]
    assert "48,000" in written[0]
    assert _corner_ink(result.path) > 0.0


def test_an_aggregated_chart_says_so_on_the_chart(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    written = _notice_texts(monkeypatch)
    spec = chart_spec(
        transforms=[Transform(type=TransformType.AGGREGATE)],
        integrity=Integrity(
            aggregated=True,
            aggregation_labels=["sum(total) by month"],
            plotted_row_count=MONTHS,
            source_row_count=5000,
        ),
    )
    render.render(spec, _rows(), tmp_path / "agg.png", strict=False)

    assert len(written) == 1
    assert "sum(total) by month" in written[0]


def test_a_chart_that_changed_nothing_carries_no_notice(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    written = _notice_texts(monkeypatch)
    plain = render.render(chart_spec(), _rows(), tmp_path / "plain.png", strict=False)

    assert written == []
    assert "اختزال" not in plain.integrity_text
    assert "مجمَّع" not in plain.integrity_text
    # المعرّف الداخلي مش اسم بند: السطر ما بيتكتبش لما مفيش اسم معروض.
    assert "مصدر البيانات" not in plain.integrity_text
