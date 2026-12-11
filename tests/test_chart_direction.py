"""Which way a chart's categories read, on real rendered charts.

The drawing path mirrors the categories of the marks a reader scans, using the
direction the spec already carries. These tests render real charts and read the
positions back from ``RenderResult.boxes`` instead of trusting a flag.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest

from omni.viz.models import Channel, ChartSpec, DataRef, FieldRef, MarkType, Theme
from omni.viz.render import render

MONTHS = ["يناير", "فبراير", "مارس"]
ROWS = [
    {"الشهر": "يناير", "المبلغ": 10.0},
    {"الشهر": "فبراير", "المبلغ": 20.0},
    {"الشهر": "مارس", "المبلغ": 15.0},
]


def _spec(mark: MarkType, direction: str) -> ChartSpec:
    return ChartSpec(
        chart_id="direction-test",
        title_ar="المبيعات حسب الشهر",
        title_en="sales by month",
        mark=mark,
        data=DataRef(
            dataset_id="ds-direction",
            dataset_hash="0" * 64,
            row_count=len(ROWS),
            columns=["الشهر", "المبلغ"],
        ),
        encoding={
            Channel.X: FieldRef(field="الشهر", dtype="text"),
            Channel.Y: FieldRef(field="المبلغ", dtype="money"),
        },
        theme=Theme(direction=direction),  # type: ignore[arg-type]
        created_at=datetime(2026, 12, 8, tzinfo=UTC),
        provenance_node_id="ds-direction",
    )


def _boxes(
    mark: MarkType, direction: str, target: Path
) -> dict[str, tuple[float, float, float, float]]:
    result = render(_spec(mark, direction), ROWS, target)
    return dict(result.boxes)


@pytest.mark.parametrize("mark", [MarkType.COLUMN, MarkType.LINE, MarkType.AREA, MarkType.POINT])
def test_arabic_chart_puts_the_first_category_on_the_right(mark: MarkType, tmp_path: Path) -> None:
    """A right-to-left chart meets its first category first, coming from the right."""
    arabic = _boxes(mark, "rtl", tmp_path / f"{mark.value}-rtl.png")
    left_to_right = [label for label, _box in sorted(arabic.items(), key=lambda item: item[1][0])]
    assert left_to_right == list(reversed(MONTHS))


@pytest.mark.parametrize("mark", [MarkType.COLUMN, MarkType.LINE, MarkType.AREA, MarkType.POINT])
def test_english_chart_keeps_the_order_the_rows_arrived_in(mark: MarkType, tmp_path: Path) -> None:
    """The same rows, drawn for a left-to-right reader, stay in data order."""
    english = _boxes(mark, "ltr", tmp_path / f"{mark.value}-ltr.png")
    left_to_right = [label for label, _box in sorted(english.items(), key=lambda item: item[1][0])]
    assert left_to_right == MONTHS


def test_horizontal_bar_mirrors_its_value_axis_and_keeps_its_category_rows(tmp_path: Path) -> None:
    """A horizontal bar is read top to bottom, so its rows stay put.

    What turns around is the value axis: the bars start at the reader's right
    hand instead of the left.
    """
    arabic = _boxes(MarkType.BAR, "rtl", tmp_path / "bar-rtl.png")
    english = _boxes(MarkType.BAR, "ltr", tmp_path / "bar-ltr.png")
    assert set(arabic) == set(english) == set(MONTHS)
    # The row a bar sits on does not move: the same rows, in the same order, at
    # the same spacing. The absolute y differs because the two charts put the
    # same Arabic labels on opposite sides of the plot box, so a face with
    # different metrics moves the box by a fraction of a line. That is layout,
    # not a row changing place. Measured on the 300-dpi page render: pitch
    # differs by 1.0px, row tops by 2.94 / 1.94 / 0.94px, row height by 0.80px
    # (٣× the numbers this test recorded at 144 dpi, because the type is now
    # ٣× bigger in pixels at the same physical size).
    pitch_arabic = [arabic[MONTHS[i + 1]][1] - arabic[MONTHS[i]][1] for i in range(len(MONTHS) - 1)]
    pitch_english = [
        english[MONTHS[i + 1]][1] - english[MONTHS[i]][1] for i in range(len(MONTHS) - 1)
    ]
    assert pitch_arabic == pytest.approx(pitch_english, abs=1.5)
    for label in MONTHS:
        # box is (x0, y0, x1, y1)
        assert arabic[label][1] == pytest.approx(english[label][1], abs=3.5)
        assert arabic[label][3] - arabic[label][1] == pytest.approx(
            english[label][3] - english[label][1], abs=1.5
        )
        # its value edge does move
        assert arabic[label][0] != pytest.approx(english[label][0])


def test_the_designer_preview_gets_its_direction_from_the_default_theme() -> None:
    """The preview in the designer builds its spec with a default ``Theme``.

    The spec's own theme decides the direction, so the preview is mirrored only
    for as long as that default stays Arabic. Pinned here because a renderer
    change would never show it.
    """
    from omni.viz.models import Theme  # noqa: PLC0415 - kept beside the claim it makes

    assert Theme().direction == "rtl"
