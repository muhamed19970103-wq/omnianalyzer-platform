"""Wire the visualization engine into a report, so the hook is not a gap.

The report already declares a figure hook with a chart id and a spec path. This
module fills it: it draws the chart, writes the spec next to the drawing, and
returns the report's ``Figure`` carrying both, so a reader of the PDF sees the
picture and an auditor can open the spec that produced it.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

from omni.reporting.model import Figure
from omni.viz.render import render

__all__ = ["PRINT_DPI", "RENDER_DPI", "TEXT_WIDTH_INCHES", "WIDE_TEXT_WIDTH_INCHES", "figure_for"]

#: عرض العمود النصي في تقرير A4: ٢١ سم ناقص هامش ٢ سم من الناحيتين = ١٧ سم.
#: الرسم بيترسم بالعرض الده بالظبط، فاللي بيتحسب على الشاشة هو اللي على الورق.
TEXT_WIDTH_INCHES = 17.0 / 2.54

#: نفس العمود على صفحة بالعرض: ٢٩.٧ − ٢×٢ = ٢٥.٧ سم. الجدول العريض والرسم اللي
#: جنبه بيتحطوا بالعرض الكامل ده.
WIDE_TEXT_WIDTH_INCHES = 25.7 / 2.54

#: دقة الطباعة المطلوبة على الورق.
PRINT_DPI = 300

#: الدقة اللي بنرسم بيها. الرسم ممكن يقع على صفحة بالعرض، فبيترسم مرة واحدة
#: تكفي أوسع عرض: ٣٠٠ × ٢٥.٧/١٧ ≈ ٤٥٤ نقطة/بوصة عند عرض ١٧ سم. على صفحة طولية
#: النتيجة أعلى من ٣٠٠ (مش أقل)، وعلى صفحة بالعرض بتطلع ٣٠٠ بالظبط.
RENDER_DPI = math.ceil(PRINT_DPI * WIDE_TEXT_WIDTH_INCHES / TEXT_WIDTH_INCHES)


def figure_for(
    spec: Any,
    rows: Any,
    out_dir: str | Path,
    *,
    caption_ar: str | None = None,
    caption_en: str | None = None,
    size: tuple[float, float] | None = None,
    dpi: int | None = None,
    show_values: bool = True,
) -> Figure:
    """Draw a chart and return the report figure that points at it.

    ``show_values`` is on here and off in the app: a printed page has no hover,
    so the figure on it carries the number at the end of every bar. The spec
    written next to the picture is the spec that drew it, so it says so too.
    """
    directory = Path(out_dir)
    directory.mkdir(parents=True, exist_ok=True)
    image = directory / f"{spec.chart_id}.png"
    spec = spec.model_copy(update={"show_values": show_values})
    # ٢.٤:١: عرض العمود النصي كامل. النسبة دي بتفضل مقروءة على أضيق عرض بيتعرض
    # بيه الرسم (العمود الطولي ٦.٧ بوصة = ٢.٨ بوصة ارتفاع). أفلطح من كده
    # الأرقام تحت الأعمدة السالبة بتلزق في تسميات المحور — مقيس على صورة مطبوعة.
    drawn_size = size or (TEXT_WIDTH_INCHES, TEXT_WIDTH_INCHES / 2.4)
    render(spec, rows, image, fmt="png", size=drawn_size, dpi=dpi or RENDER_DPI)
    spec_file = directory / f"{spec.chart_id}.json"
    spec_file.write_text(
        json.dumps(spec.model_dump(mode="json"), ensure_ascii=False, indent=2, sort_keys=True),
        encoding="utf-8",
    )
    return Figure(
        chart_id=spec.chart_id,
        spec_path=str(spec_file),
        caption_ar=caption_ar or spec.title_ar,
        caption_en=caption_en or spec.title_en,
        image_path=str(image),
        alt_ar=spec.title_ar,
        alt_en=spec.title_en,
    )
