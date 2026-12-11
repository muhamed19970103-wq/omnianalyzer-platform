"""الرسم بيتعرّف بالبوصة والنقطة، والتحويل للبكسل بيحصل وقت الرسم.

العيب اللي الاختبارات دي بتحرسه: الرسمة كانت ١٢٩٦×٧٢٠ بنص ٢ نقطة، فالكارت لما
يتطبع في تقرير A4 الأرقام بتطلع ربع حجم خط التقرير ومحدش يقراها. الرسمة دلوقتي
بعرض عمود التقرير بالبوصة، والنص بالنقطة، واللي بيتحول هو البكسل بس.
"""

from __future__ import annotations

from pathlib import Path

import matplotlib
import numpy as np
from PIL import Image
from tests.factories import chart_spec

from omni.viz import render

matplotlib.use("Agg")

#: صفوف الرسمة اللي بنقيس عليها.
ROWS = [
    {"month": month, "total": value}
    for month, value in (("يناير", 120.0), ("فبراير", 200.0), ("مارس", 150.0))
]


def _text_bands(path: Path, *, from_left: float = 0.86) -> list[int]:
    """ارتفاعات سطور النص في الهامش الأيمن، بالبكسل."""
    image = np.asarray(Image.open(path).convert("L"))
    height, width = image.shape
    strip = image[:, int(width * from_left) :] < 170
    bands: list[int] = []
    start: int | None = None
    for row in range(height):
        ink = bool(strip[row].any())
        if ink and start is None:
            start = row
        elif not ink and start is not None:
            bands.append(row - start)
            start = None
    return bands


def test_the_chart_is_drawn_at_page_size_not_screen_size(tmp_path: Path) -> None:
    result = render.render(chart_spec(), ROWS, tmp_path / "page.png")

    assert (result.width_px, result.height_px) == (
        round(render.CHART_WIDTH_INCHES * render.CHART_DPI),
        round(render.CHART_HEIGHT_INCHES * render.CHART_DPI),
    )
    # ٦.٥ × ٣.٦ بوصة على ٣٠٠ نقطة/بوصة
    assert (result.width_px, result.height_px) == (1950, 1080)


def test_the_axis_digits_are_ten_points_on_paper(tmp_path: Path) -> None:
    """تسمية المحور: كانت ٨ بكسل (٢ نقطة)، وبقت ٢٥ بكسل (١٠ نقطة).

    ارتفاع حبر الرقم مش ارتفاع السطر: السطر ١٠ نقطة = ٤٢ بكسل، وحبر الأرقام
    حوالي ٦٠٪ منه.
    """
    target = tmp_path / "type.png"
    render.render(chart_spec(), ROWS, target)

    heights = [height for height in _text_bands(target, from_left=0.95) if height > 10]
    assert heights, heights
    assert 18 <= min(heights) <= 30, heights
    assert 24 <= max(heights) <= 30, heights


def test_the_axis_title_is_ten_points_on_paper(tmp_path: Path) -> None:
    target = tmp_path / "title.png"
    render.render(chart_spec(), ROWS, target)

    heights = [height for height in _text_bands(target, from_left=0.86) if 8 < height < 100]
    assert heights, heights
    assert 36 <= max(heights) <= 48, heights
