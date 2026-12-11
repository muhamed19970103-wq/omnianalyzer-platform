"""The renderer: one spec in, one faithful picture out.

Three promises shape this module. A chart draws only the rows it was given, and
says so when it aggregated or dropped any of them. Arabic is joined and ordered
before it reaches the canvas, while numbers keep their Latin left-to-right run.
And a picture is reproducible: the same spec and rows produce the same bytes, so
a golden image means something.
"""

from __future__ import annotations

import math
import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Any, cast

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.axes import Axes
from matplotlib.colors import LogNorm
from matplotlib.figure import Figure
from matplotlib.font_manager import FontProperties, fontManager
from matplotlib.ticker import FuncFormatter, MaxNLocator

from omni.format.numbers import number_text
from omni.viz.axis import axis_ticks
from omni.viz.categories import OTHER_LABEL, CategoryCap, cap_categories
from omni.viz.design_style import ChartStyle, thousands
from omni.viz.lint import LintIssue, assert_clean
from omni.viz.models import (
    Aggregate,
    Channel,
    ChartSpec,
    Integrity,
    MarkType,
)
from omni.viz.palettes import categorical, check_contrast
from omni.viz.shaping import (
    aggregate_label,
    arabic_month,
    format_number,
    integrity_label,
    shape,
)

#: مقاس الرسم بالبوصة، والتحويل للبكسل بيحصل وقت الرسم. الرسمة دي بتتحط في
#: عمود تقرير A4 (١٧ سم) وبعدها بتتطبع، فالمقاس لازم يكون مقاس ورق، مش مقاس
#: شاشة: ٦.٥ بوصة عرض على ٣٠٠ نقطة/بوصة = ١٩٥٠×١٠٨٠ بكسل.
CHART_WIDTH_INCHES = 6.5
CHART_HEIGHT_INCHES = 3.6
CHART_DPI = 300

#: أحجام الخط بالنقطة. النقطة بتتطبع ١/٧٢ بوصة مهما كانت دقة الصورة، فالحجم
#: ده هو اللي القارئ بيشوفه على الورق. ١٠ نقطة على ٣٠٠ نقطة/بوصة = ٤٢ بكسل.
AXIS_TICK_POINTS = 10
AXIS_TITLE_POINTS = 10
VALUE_LABEL_POINTS = 10
TITLE_POINTS = 13
CAPTION_POINTS = 7.5

__all__ = [
    "LARGE_ROW_LIMIT",
    "LINE_TARGET_POINTS",
    "SUPPORTED_MARKS",
    "RenderError",
    "RenderResult",
    "render",
]

#: Above this many rows a scatter is binned and a line is reduced before drawing.
#: A hundred thousand marks are already a blot at the size a chart is drawn.
LARGE_ROW_LIMIT = 100_000

#: Points a reduced line keeps (largest-triangle-three-buckets).
LINE_TARGET_POINTS = 2_000

#: Cells a binned scatter is counted into, across and down.
DENSITY_BINS = (160, 120)

#: Marks this renderer draws. A mark outside the set is refused by name rather
#: than drawn as something else.
SUPPORTED_MARKS = frozenset(
    {
        MarkType.COLUMN,
        MarkType.BAR,
        MarkType.LINE,
        MarkType.AREA,
        MarkType.POINT,
        MarkType.TICK,
        MarkType.HISTOGRAM,
        MarkType.HEATMAP,
        MarkType.CONTROL_CHART,
        MarkType.WATERFALL,
        MarkType.PARETO,
        MarkType.BOX,
        MarkType.VIOLIN,
        MarkType.GAUGE,
        MarkType.FUNNEL,
        MarkType.CANDLESTICK,
        MarkType.GANTT,
        MarkType.PIE,
        MarkType.DONUT,
        MarkType.TREEMAP,
        MarkType.SUNBURST,
        MarkType.SANKEY,
        MarkType.NETWORK,
        MarkType.MAP,
        MarkType.RADAR,
        MarkType.CALENDAR_HEATMAP,
        MarkType.BULLET,
        MarkType.SMALL_MULTIPLES,
    }
)

#: Specific refusal messages for marks without a built-in renderer.
UNSUPPORTED_REASON: dict[MarkType, str] = {}

#: The Arabic face that travels inside the program, so a chart drawn on a machine
#: with no Arabic font installed still draws Arabic. It ships in the package and
#: the spec copies that folder into the bundle; every other path below is a
#: system font that may or may not be there.
#:
#: Tajawal, not IBM Plex Sans Arabic: in Plex the Arabic-Indic «٥» is a small ring
#: and «٠» is a dot, so «٥٪» and «٠٪» read the same at label size — in a financial
#: report that is a wrong number, not a font preference. Tajawal's «٥» is open and
#: cannot be mistaken for the zero. Both weights ship, so a bold total is really
#: bold instead of a synthesised slant of the regular.
BUNDLED_ARABIC_FONT = (
    Path(__file__).resolve().parent.parent
    / "ui"
    / "assets"
    / "theme"
    / "assets"
    / "fonts"
    / "Tajawal-Regular.ttf"
)
BUNDLED_ARABIC_BOLD_FONT = BUNDLED_ARABIC_FONT.with_name("Tajawal-Bold.ttf")

#: The Latin face matplotlib ships itself, used as the second family in a label
#: that mixes Arabic with a number or a unit.
LATIN_FALLBACK = "DejaVu Sans"

ARABIC_FONT_PATHS = (
    str(BUNDLED_ARABIC_FONT),
    "/usr/share/fonts/truetype/noto/NotoNaskhArabic-Regular.ttf",
    "/usr/share/fonts/truetype/noto/NotoKufiArabic-Regular.ttf",
    # Windows ships Arabic-capable faces in its own font folder; a chart drawn on
    # a Windows machine found none of the paths above and fell back to a face
    # with no Arabic glyphs.
    "C:/Windows/Fonts/segoeui.ttf",
    "C:/Windows/Fonts/tahoma.ttf",
    "C:/Windows/Fonts/trado.ttf",
    "C:/Windows/Fonts/arial.ttf",
)

#: A candle carries open, high, low and close.
OHLC_COLUMNS = 4

#: WCAG floor for graphical objects; a fill below it is drawn with a dark edge.
MIN_CONTRAST = 3.0

AGGREGATE_FUNCTIONS: dict[Aggregate, str] = {
    Aggregate.SUM: "sum",
    Aggregate.MEAN: "mean",
    Aggregate.MEDIAN: "median",
    Aggregate.MIN: "min",
    Aggregate.MAX: "max",
    Aggregate.COUNT: "count",
    Aggregate.COUNT_DISTINCT: "nunique",
    Aggregate.STDDEV: "std",
    Aggregate.VAR: "var",
    Aggregate.P01: "p01",
    Aggregate.P05: "p05",
    Aggregate.P95: "p95",
    Aggregate.P99: "p99",
}


#: An ISO period as a data column writes it: ``2026-10`` or ``2026-10-05``.
ISO_PERIOD = re.compile(r"^(\d{4})-(\d{2})(?:-(\d{2}))?$")


def _arabic_period_ticks(axes: Any) -> None:
    """Rewrite ISO date ticks as the Arabic period they name.

    A month axis reading "2026-10" under an Arabic title is the same defect as a
    caption nobody can read: the reader says أكتوبر ٢٠٢٦, and a chart that prints
    the column's raw ISO string has not been read by anyone who speaks Arabic.
    """
    for setter, getter in (
        (axes.set_xticklabels, axes.get_xticklabels),
        (axes.set_yticklabels, axes.get_yticklabels),
    ):
        current = [label.get_text() for label in getter()]
        rewritten = [_arabic_period(text) for text in current]
        if rewritten != current:
            # The labels are installed rather than edited in place: a fixed
            # formatter regenerates tick text on draw and would drop the edit.
            setter(rewritten)


def _arabic_period(text: str) -> str:
    """One ISO tick as the Arabic period it names, or the text unchanged."""
    match = ISO_PERIOD.match(text.strip())
    if match is None:
        return text
    year, month, day = match.groups()
    period = arabic_month(f"{year}-{month}")
    return period if day is None else f"{format_number(int(day), places=0)} {period}"


def _label_formatter(pattern: str) -> Any:
    """A tick formatter for an axis's ``label_format``, or a refusal.

    The spec asks for the shape the reader needs: ``#,##0.00`` for an amount,
    ``#,##0`` for a count. A pattern this renderer cannot honour is refused
    rather than quietly drawn as a bare number, because a chart whose labels
    ignore the format it asked for is a chart that misreports its own numbers.
    """
    text = pattern.strip()
    percent = text.endswith("%")
    if percent:
        text = text[:-1]
    whole, _, fraction = text.partition(".")
    if not text or set(text) - set("#,0.") or text.count(".") > 1 or set(fraction) - set("0"):
        raise RenderError(f"label_format {pattern!r} is not a format this renderer knows")
    grouped = "," in whole
    places = len(fraction)

    def _format(value: float, _position: Any = None) -> str:
        if math.isnan(value) or math.isinf(value):
            return ""
        shown = format_number(value * 100 if percent else value, places=places, thousands=grouped)
        return f"{shown}%" if percent else shown

    return FuncFormatter(_format)


def _axis_carries_words(axis: Any) -> bool:
    """True when the axis labels are words, not numbers the formatter may rewrite."""
    digits = "-.,٪%٠١٢٣٤٥٦٧٨٩"
    for label in axis.get_ticklabels():
        text = label.get_text().strip()
        if text and not any(character.isdigit() or character in digits for character in text):
            return True
    return False


def _value_axis_numbers(axes: Axes, spec: ChartSpec) -> None:
    """أرقام محور القيم من نفس قاعدة البرنامج، مش من صيغة matplotlib.

    الرسم اللي جنبه «أكتوبر ٢٠٢٦» على المحور الأفقي و«5000» على الرأسي بيقرا
    كأنه من برنامجين. الشكل ونظام الأرقام بيجوا من `omni.format.numbers`،
    فالمحور هنا مش بيعمل تحويل بنفسه.
    """
    x_channel, _y_channel = _channel_axes(spec)
    axis = axes.yaxis if x_channel is Channel.X else axes.xaxis
    # A mark may have already put words on that axis: the calendar heatmap names
    # the weekdays there, and a number formatter installed on top replaces
    # «الأحد» with «0». An axis whose labels carry no digit is a words axis and
    # keeps what the mark wrote; a value axis still gets the program's numbers.
    if _axis_carries_words(axis):
        return

    def _formatted(value: float, _position: Any = None) -> str:
        # نفس نداء اللوحة بالحرف (`ui/shell/dashboard.py`: number_text(value,
        # "number", max_places=4)): السلسلة الواحدة لازم تتقري بنفس الشكل على
        # الشاشة وعلى الورق. قبل كده الورق كان بيسيب فاصل الآلاف (1000 مقابل
        # 1,000) وبيحسب خانات كل علامة لوحدها (0.2 مقابل 0.20).
        return number_text(value, "number", max_places=4)

    axis.set_major_formatter(FuncFormatter(_formatted))


def _caption_parts(
    spec: ChartSpec,
    style: ChartStyle | None,
    aggregation_labels: Sequence[str],
    integrity: str,
) -> list[str]:
    """The line under a chart: where the numbers came from, and what was done to them.

    A card that names its source in its own header drops the source here, and
    then the line carries only the aggregation and integrity notes. With none of
    the three there is no line at all.
    """
    parts: list[str] = []
    if style is None or style.show_source:
        lang = "ar" if spec.theme.direction == "rtl" else "en"
        named = (spec.data.label_ar if lang == "ar" else spec.data.label_en) or ""
        # معرّف داخلي (`node-1`, `dataset:audit`) مش اسم بند: على شاشة محاسب
        # يا اسم المستخدم شايفه، يا السطر ما يتكتبش. المعرّف لسه في السكيما.
        if named:
            parts.append(f"مصدر البيانات: {named}")
    if aggregation_labels:
        # الصندوق جوه الرسمة بيقول نفس الجملة؛ مش هنكرّرها تحت الصورة.
        extra = [label for label in aggregation_labels if label and label not in integrity]
        if extra:
            parts.append(", ".join(extra))
    if integrity:
        parts.append(integrity)
    return parts


def _apply_label_formats(axes: Axes, spec: ChartSpec) -> None:
    """Install every axis's own ``label_format`` on the ticks that axis draws."""
    x_channel, _y_channel = _channel_axes(spec)
    for axis in spec.axes:
        if not axis.label_format:
            continue
        target = axes.xaxis if axis.channel is x_channel else axes.yaxis
        target.set_major_formatter(_label_formatter(axis.label_format))


class RenderError(ValueError):
    """Raised when a spec cannot be drawn faithfully."""


#: Where the aggregation notice sits inside the frame, in axes fractions, and
#: how large it is drawn. It sits with the marks it describes: a caption under
#: the chart is easy to read past.
INTEGRITY_NOTICE_LEFT = 0.005
INTEGRITY_NOTICE_RIGHT = 0.995
INTEGRITY_NOTICE_Y = 1.01
INTEGRITY_NOTICE_SIZE = 7.5


def _draw_integrity_notice(
    axes: Any, text: str, *, foreground: str, background: str, side: str = "right"
) -> None:
    """Write the aggregation or downsampling notice inside the frame.

    A reader who cannot see that the numbers were folded, capped or reduced will
    read them as the rows that came in. The sentence saying what was done goes on
    the chart, not only in the caption.
    """
    # The value axis title sits on the right in an RTL chart and on the left in an
    # LTR one, so the notice takes the opposite corner and does not cover it.
    on_right = side == "right"
    axes.text(
        INTEGRITY_NOTICE_RIGHT if on_right else INTEGRITY_NOTICE_LEFT,
        INTEGRITY_NOTICE_Y,
        shape(text, direction="ltr"),
        transform=axes.transAxes,
        ha="right" if on_right else "left",
        va="bottom",
        fontsize=INTEGRITY_NOTICE_SIZE,
        color=foreground,
        fontproperties=_arabic_font(),
        zorder=6,
        bbox={
            "boxstyle": "round,pad=0.3",
            "facecolor": background,
            "edgecolor": foreground,
            "linewidth": 0.6,
            "alpha": 0.92,
        },
    )


@dataclass(frozen=True)
class RenderResult:
    """What was written, and what the reader must be told about it.

    ``values`` is the measured column as drawn, so a caller can prove the
    picture carries the engine's numbers rather than a copy that drifted.
    """

    path: Path
    fmt: str
    width_px: int
    height_px: int
    marks_drawn: int
    warnings: tuple[LintIssue, ...]
    values: tuple[float, ...] = ()
    direction: str = "rtl"
    x_inverted: bool = False
    integrity_text: str = ""
    tick_labels: tuple[str, ...] = ()
    value_axis_side: str = "left"
    axis_titles: tuple[tuple[str, str], ...] = ()
    boxes: tuple[tuple[str, tuple[float, float, float, float]], ...] = ()
    aggregation: CategoryCap = field(default_factory=CategoryCap)
    #: الأرقام اللي اتكتبت على الأعمدة، بالترتيب المرسوم. فاضية لما يكون الخيار مقفول.
    value_labels: tuple[str, ...] = ()
    #: الرسم كله أصفار، والجملة اللي بتقول كده.
    flat_note: str = ""
    #: مدى محور القيم كما اترسم فعلًا (أوطى وأعلى قيمة على المحور).
    value_range: tuple[float, float] = (0.0, 0.0)
    #: قيم علامات محور القيم كما اترسمت، عشان حد يتأكد إن المحور مش فاضي.
    value_ticks: tuple[float, ...] = ()
    #: نص علامات محور القيم زي ما القارئ بيشوفها، مش الأرقام اللي اتولدت منها.
    value_tick_labels: tuple[str, ...] = ()


def _arabic_font() -> FontProperties:
    """Register the Arabic face and hand back a font with a Latin fallback.

    The Arabic face carries no Latin letters, so a label mixing Arabic and a
    unit or a number needs a fallback family: without it matplotlib drops the
    Latin glyphs and warns instead of drawing them.

    The family name comes from the file that was actually added, never from a
    constant. A constant is how the built Windows program ended up asking
    matplotlib for a face it had never loaded: the loop added Segoe UI and then
    requested "Noto Naskh Arabic" by name, so every text object logged
    ``findfont: Font family 'Noto Naskh Arabic' not found`` and drew the
    fallback instead of the Arabic face.
    """
    families: list[str] = []
    for candidate in ARABIC_FONT_PATHS:
        path = Path(candidate)
        if not path.is_file():
            continue
        # كل أوزان العيلة اللي عندنا بتتسجّل معاها: لو الوزن التقيل مش مسجّل،
        # matplotlib بيصنّع ميل صناعي للخط العادي وبيبان شكل تاني خالص.
        for weight_path in (path, *path.parent.glob(f"{path.stem.split('-')[0]}-*.ttf")):
            if weight_path.is_file():
                fontManager.addfont(str(weight_path))
        name = FontProperties(fname=str(path)).get_name()
        if name not in families:
            families.append(name)
        break
    families.append(LATIN_FALLBACK)
    matplotlib.rcParams["font.family"] = families
    return FontProperties(family=families)


def _frame(rows: Any) -> Any:
    """Accept pandas, polars or a list of mappings and return a DataFrame."""
    if hasattr(rows, "to_pandas"):
        return rows.to_pandas()
    if hasattr(rows, "columns") and hasattr(rows, "itertuples"):
        return rows
    if isinstance(rows, Sequence):
        return pd.DataFrame(list(rows))
    raise RenderError(f"rows of type {type(rows).__name__} cannot be drawn")


def _is_money_column(frame: Any, field: str) -> bool:
    """Whether a column holds exact decimals, which is what money arrives as.

    A count and an amount are drawn the same way, and the difference only shows
    in the label: 1,234 is a count and 1,234.00 is money. DuckDB hands an amount
    over as ``Decimal``, so the column's own values say which one it is.
    """
    try:
        column = frame[field].dropna()
    except (KeyError, TypeError, AttributeError):
        return False
    return bool(len(column)) and isinstance(column.iloc[0], Decimal)


def _reduce_large(frame: Any, spec: ChartSpec) -> tuple[Any, ChartSpec, str]:
    """Bin or downsample a table too large to draw point by point, and declare it.

    A scatter becomes counts per cell, a line keeps the points that carry its
    shape. The returned spec carries the reduction in its integrity block, so the
    notice on the picture and the caption say how many rows became how many
    marks. Anything at or under the limit, or not numeric on both axes, comes
    back untouched. The last value names what was done: "" for nothing, "density"
    when the frame is now cell counts, "series" when it is a reduced line.
    """
    x_ref, y_ref = spec.encoding.get(Channel.X), spec.encoding.get(Channel.Y)
    if (
        len(frame) <= LARGE_ROW_LIMIT
        or x_ref is None
        or y_ref is None
        or spec.mark not in (MarkType.POINT, MarkType.LINE, MarkType.AREA)
    ):
        return frame, spec, ""
    columns = [x_ref.field, y_ref.field]
    if not all(frame[name].dtype.kind in "iuf" for name in columns):
        return frame, spec, ""
    source_rows = len(frame)
    numbers = frame[columns].astype(float)
    numbers = numbers[np.isfinite(numbers).all(axis=1)]
    if spec.mark is MarkType.POINT:
        import duckdb  # noqa: PLC0415 - only a large scatter needs the engine

        from omni.viz.aggregate import bin2d  # noqa: PLC0415

        connection = duckdb.connect()
        try:
            numbers = numbers.rename(columns={columns[0]: "px", columns[1]: "py"})
            connection.register("src", numbers)
            result = bin2d(connection, "px", "py", bins=DENSITY_BINS, source="src")
        finally:
            connection.close()
        reduced = result.frame.rename(columns={"x": columns[0], "y": columns[1], "n": "count"})
        downsampling = result.downsampling(len(reduced))
        downsampling = downsampling.model_copy(update={"source_points": source_rows})
    else:
        from omni.viz.aggregate import downsample_series  # noqa: PLC0415

        ordered = numbers.sort_values(columns[0], kind="stable")
        xs, ys, downsampling = downsample_series(
            ordered[columns[0]].to_numpy(), ordered[columns[1]].to_numpy(), LINE_TARGET_POINTS
        )
        downsampling = downsampling.model_copy(update={"source_points": source_rows})
        reduced = pd.DataFrame({columns[0]: xs, columns[1]: ys})
    integrity = Integrity(
        aggregated=spec.integrity.aggregated,
        aggregation_labels=list(spec.integrity.aggregation_labels),
        downsampling=downsampling,
        plotted_row_count=len(reduced),
        source_row_count=source_rows,
        provenance_required=spec.integrity.provenance_required,
    )
    mode = "density" if spec.mark is MarkType.POINT else "series"
    return reduced, spec.model_copy(update={"integrity": integrity}), mode


def _aggregate(frame: Any, spec: ChartSpec) -> tuple[Any, list[str]]:
    """Apply the declared aggregates and describe them for the integrity line."""
    labels: list[str] = []
    x_ref = spec.encoding.get(Channel.X)
    y_ref = spec.encoding.get(Channel.Y)
    if x_ref is None or y_ref is None or y_ref.aggregate is None:
        return frame, labels
    function = AGGREGATE_FUNCTIONS[y_ref.aggregate]
    if function in ("p01", "p05", "p95", "p99"):
        quantile = int(function[1:]) / 100.0
        grouped = frame.groupby(x_ref.field, sort=False)[y_ref.field].quantile(quantile)
    else:
        grouped = frame.groupby(x_ref.field, sort=False)[y_ref.field].agg(function)
    aggregated = grouped.reset_index()
    lang = "ar" if spec.theme.direction == "rtl" else "en"
    name = (y_ref.label_ar if lang == "ar" else y_ref.label_en) or y_ref.field
    labels.append(aggregate_label(y_ref.aggregate, name, lang=lang))
    return aggregated, labels


#: The marks drawn by :mod:`omni.viz.marks_extra`, mapped to the name of the
#: function that draws each one. The names, not the functions, because that module
#: raises this module's error and importing it here would be a cycle. A mark
#: cannot be listed as supported without an entry here.
EXTRA_MARK_DRAWERS: dict[MarkType, str] = {
    MarkType.TREEMAP: "draw_treemap",
    MarkType.SUNBURST: "draw_sunburst",
    MarkType.SANKEY: "draw_sankey",
    MarkType.NETWORK: "draw_network",
    MarkType.MAP: "draw_map",
    MarkType.RADAR: "draw_radar",
    MarkType.CALENDAR_HEATMAP: "draw_calendar_heatmap",
    MarkType.BULLET: "draw_bullet",
    MarkType.SMALL_MULTIPLES: "draw_small_multiples",
}

#: Marks whose x axis is a list of categories drawn one per mark, and therefore
#: the marks a category cap protects. A histogram bins numbers and a heatmap is a
#: grid, so neither is capped.
CAPPED_MARKS: tuple[MarkType, ...] = (
    MarkType.COLUMN,
    MarkType.BAR,
    MarkType.LINE,
    MarkType.AREA,
    MarkType.POINT,
    MarkType.PARETO,
)

MAX_TICK_LABELS = 14

#: More decimals than this on an axis is noise, not precision.
MAX_TICK_PLACES = 6


def _thin_labels(labels: list[str], limit: int = MAX_TICK_LABELS) -> list[str]:
    """Keep every k-th label when there are too many to read side by side.

    Every bar stays; only the text thins, so the picture keeps all its data and
    the axis stays legible.
    """
    if len(labels) <= limit:
        return labels
    stride = -(-len(labels) // limit)
    return [label if index % stride == 0 else "" for index, label in enumerate(labels)]


def _tick_text(values: Sequence[Any], *, numeric: bool) -> list[str]:
    """Axis labels: numbers stay Latin and grouped, text is shaped."""
    if numeric:
        numbers = [float(value) for value in values]
        places = _tick_places(numbers)
        return [format_number(number, places=places) for number in numbers]
    return [shape(str(value)) for value in values]


def _tick_places(numbers: Sequence[float]) -> int:
    """How many decimals the axis needs to keep its ticks apart.

    Rounding every tick to a whole number turned an axis of 0.25, 0.5, 0.75 into
    «0, 0, 1»: four different heights, three labels saying zero. The places come
    from the values themselves, so a share axis reads 0.25 and an amount axis of
    thousands still reads 250.
    """
    places = 0
    for number in numbers:
        if float(number).is_integer():
            continue
        text = repr(float(number))
        if "e" in text or "E" in text:
            places = MAX_TICK_PLACES
            continue
        if "." in text:
            places = max(places, len(text.split(".", 1)[1]))
    return min(places, MAX_TICK_PLACES)


#: عدد علامات محور القيم اللي بنستهدفه، بغض النظر عن ارتفاع الرسمة.
VALUE_TICK_TARGET = 4

#: أقل عدد علامات يستحق إننا نحط أرقامها بدل ما نسيب matplotlib يختار.
MIN_VALUE_TICKS = 2


def _nice_value_ticks(low: float, high: float, target: int = VALUE_TICK_TARGET) -> list[float]:
    """علامات محور القيم بأرقام مستديرة، عددها من المدى مش من ارتفاع الرسمة.

    matplotlib بيختار عدد العلامات من المساحة المتاحة، فرسمة عريضة قصيرة بتطلع
    بعلامتين أو تلاتة وواحدة طويلة بخمسة. الورق بيتطبع بمقاس واحد، فالمحور لازم
    يفضل زي ما هو مهما كان ارتفاع الرسمة.
    """
    span = high - low
    if span <= 0:
        return []
    raw = span / max(target - 1, 1)
    magnitude = 10.0 ** math.floor(math.log10(raw))
    step = magnitude
    for factor in (1.0, 2.0, 2.5, 5.0, 10.0):
        step = factor * magnitude
        if span / step <= target:
            break
    start = math.ceil(low / step) * step
    ticks: list[float] = []
    value = start
    while value <= high + step * 1e-9:
        ticks.append(round(value, 10))
        value += step
    return ticks


def _value_axis(axes: Axes, spec: ChartSpec) -> Any:
    """المحور اللي بيحمل القيمة: أفقي في البار، رأسي في الباقي."""
    return axes.xaxis if spec.mark is MarkType.BAR else axes.yaxis


VALUE_AXIS_MARKS: frozenset[MarkType] = frozenset(
    {
        MarkType.COLUMN,
        MarkType.BAR,
        MarkType.LINE,
        MarkType.AREA,
        MarkType.POINT,
        MarkType.HISTOGRAM,
        MarkType.CONTROL_CHART,
        MarkType.WATERFALL,
        MarkType.PARETO,
        MarkType.BOX,
        MarkType.VIOLIN,
        MarkType.CANDLESTICK,
        MarkType.GANTT,
        MarkType.HEATMAP,
    }
)


def _channel_axes(spec: ChartSpec) -> tuple[Channel, Channel]:
    """Which channel rides the horizontal axis, and which the vertical one.

    A horizontal bar carries its categories on the vertical axis, so the value
    channel is the horizontal one there and the titles must follow.
    """
    if spec.mark is MarkType.BAR:
        return Channel.Y, Channel.X
    return Channel.X, Channel.Y


def _style_axis(
    axes: Axes,
    spec: ChartSpec,
    font: FontProperties | None,
    style: ChartStyle | None = None,
) -> dict[str, str]:
    """Direction, gridlines, spines and axis titles; returns the titles applied."""
    theme = spec.theme
    if style is not None:
        background: str = style.background or "none"
        foreground = style.foreground
    else:
        background = "#101418" if theme.dark_mode else "#FFFFFF"
        foreground = "#E8EAED" if theme.dark_mode else "#1A1A1A"
    axes.set_facecolor(background)
    axes.figure.set_facecolor(background)
    for spine in ("top", "right"):
        axes.spines[spine].set_visible(False)
    for spine in ("left", "bottom"):
        axes.spines[spine].set_color(foreground)
    axes.tick_params(colors=foreground, labelsize=AXIS_TICK_POINTS)
    if theme.direction == "rtl":
        axes.yaxis.tick_right()
        axes.yaxis.set_label_position("right")
        if spec.mark in VALUE_AXIS_MARKS:
            # in RTL the value axis stands where the reader starts, beside the ticks
            axes.spines["left"].set_visible(False)
            axes.spines["right"].set_visible(True)
            axes.spines["right"].set_color(foreground)
    x_channel, y_channel = _channel_axes(spec)
    titles = {
        axis.channel: axis.title_ar if theme.direction == "rtl" else axis.title_en
        for axis in spec.axes
    }
    applied: dict[str, str] = {}
    x_title = titles.get(x_channel, "")
    if x_title:
        axes.set_xlabel(
            shape(x_title, direction=theme.direction),
            color=foreground,
            fontproperties=font,
            fontsize=10,
        )
        applied["x"] = x_title
    y_title = titles.get(y_channel, "")
    if y_title:
        text = shape(y_title, direction=theme.direction)
        if theme.direction == "rtl":
            # a rotated Arabic y title reads sideways; in RTL it sits above the axis
            axes.text(
                1.0,
                1.02,
                text,
                transform=axes.transAxes,
                ha="right",
                va="bottom",
                color=foreground,
                fontproperties=font,
                fontsize=10,
            )
        else:
            axes.set_ylabel(text, color=foreground, fontproperties=font, fontsize=AXIS_TITLE_POINTS)
        applied["y"] = y_title
    if any(axis.gridlines for axis in spec.axes):
        axes.grid(True, color=foreground, alpha=0.12, linewidth=0.6)
        axes.set_axisbelow(True)
    return applied


#: المسافة بين الرقم ونهاية عموده، نسبة من مدى المحور. رقم ثابت بالبيانات كان
#: بيحط رقم الصفر فوق عند نص المحور بدل ما يلزق في خط الصفر.
VALUE_LABEL_GAP = 0.03

#: تحت الرقم ده، القيمة عدد صحيح: 1.000000001 مش بتستحق خانتين عشريتين على العمود.
WHOLE_EPSILON = 1e-9

#: مساحة زيادة فوق وتحت الأعمدة لما الرقم بيتكتب عليها، نسبة من مدى المحور.
#: الرسم المسطح (نسبة عريضة وارتفاع صغير) كان الرقم فيه بيلزق في تسميات المحور،
#: لأن المحور بيسيب ٥٪ بس، والرقم محتاج مكانه.
VALUE_LABEL_ROOM = 0.12

#: جملة الرسم المسطح: رسم كله أصفار مش ممكن تتفرق بينه وبين رسم فشل.
FLAT_NOTE = {"ar": "لا فروق", "en": "no differences"}


def _value_label_text(value: float) -> str:
    """رقم العمود كما بيتكتب: من غير خانات مخترعة، وبنفس أرقام المحور.

    «١٦٨,٥٢٥.٠٠» على عمود بيتقرا «١٦٨,٥٢٥...»، لأن الصفر العربي-الهندي نقطة:
    الخانتين اللي مش بتزيد رقم بتتحول نقطتين جنب العلامة العشرية.
    """
    if abs(value - round(value)) < WHOLE_EPSILON:
        return format_number(value, places=0)
    return format_number(value, places=2)


def _label_ink(spec: ChartSpec) -> str:
    return "#E8EAED" if spec.theme.dark_mode else "#1A1A1A"


#: أقل مسافة بين رقمين على المحور كنسبة من عرض الرقم نفسه.
LABEL_CLEARANCE = 1.15


def _label_stride(texts: Sequence[str], count: int) -> int:
    """كل كام عمود يتكتب رقمه، عشان الأرقام ما تتراكبش.

    العمود اللي عرضه أصغر من رقمه بيكتب رقم فوق رقم، والقارئ بيشوف خربشة.
    الرقم بياخد مكانه من عرض مساحة الرسم بالنقاط، والقرار هنا مش في الرسم.
    """
    if count <= 1:
        return 1
    usable_points = CHART_WIDTH_INCHES * 72 - 90
    spacing = usable_points / count
    widest = max((len(text) for text in texts), default=1) * VALUE_LABEL_POINTS * 0.62
    stride = 1
    while stride < count and spacing * stride < widest * LABEL_CLEARANCE:
        stride += 1
    return stride


def _write_value_labels(
    axes: Axes, positions: Sequence[float], values: Sequence[float], spec: ChartSpec
) -> tuple[str, ...]:
    """رقم عند نهاية كل عمود، جوه المحور، وملزوق في نهايته مهما كان مدى القيم."""
    low, high = min(values), max(values)
    span = high - low
    gap = span * VALUE_LABEL_GAP if span else max(abs(high) * VALUE_LABEL_GAP, 0.05)
    font = _arabic_font()
    texts = [_value_label_text(value) for value in values]
    stride = _label_stride(texts, len(texts))
    written: list[str] = []
    for index, (position, value) in enumerate(zip(positions, values, strict=True)):
        text = texts[index]
        if index % stride:
            written.append("")
            continue
        above = value >= 0
        axes.text(
            position,
            value + (gap if above else -gap),
            text,
            ha="center",
            va="bottom" if above else "top",
            fontsize=VALUE_LABEL_POINTS,
            color=_label_ink(spec),
            fontproperties=font,
            zorder=6,
        )
        written.append(text)
    return tuple(written)


def _write_bar_value_labels(
    axes: Axes, positions: Sequence[float], values: Sequence[float], spec: ChartSpec
) -> tuple[str, ...]:
    """نفس الفكرة في الأعمدة الأفقية: الرقم عند طرف العمود."""
    low, high = min(values), max(values)
    span = high - low
    gap = span * VALUE_LABEL_GAP if span else max(abs(high) * VALUE_LABEL_GAP, 0.05)
    font = _arabic_font()
    written: list[str] = []
    for position, value in zip(positions, values, strict=True):
        text = _value_label_text(value)
        right = value >= 0
        axes.text(
            value + (gap if right else -gap),
            position,
            text,
            ha="left" if right else "right",
            va="center",
            fontsize=VALUE_LABEL_POINTS,
            color=_label_ink(spec),
            fontproperties=font,
            zorder=6,
        )
        written.append(text)
    return tuple(written)


def _expand_for_labels(axes: Axes, values: Sequence[float]) -> None:
    """توسيع المحور عند الناحية اللي بيتكتب فيها رقم، عشان الرقم ما يلزقش في الحد."""
    low, high = axes.get_ylim()
    span = high - low
    if not span:
        return
    room = span * VALUE_LABEL_ROOM
    top = room if any(value > 0 for value in values) else 0.0
    bottom = room if any(value < 0 for value in values) else 0.0
    axes.set_ylim(low - bottom, high + top)


def _say_flat(axes: Axes, spec: ChartSpec) -> str:
    """الرسم المسطح بيقول إنه مسطح، وإلا القارئ مش هيعرف يفرقه عن رسم واقع."""
    lang = "ar" if spec.theme.direction == "rtl" else "en"
    note = FLAT_NOTE[lang]
    axes.text(
        0.5,
        0.5,
        shape(note, direction=spec.theme.direction),
        transform=axes.transAxes,
        ha="center",
        va="center",
        fontsize=13,
        color="#4A4A4A" if not spec.theme.dark_mode else "#B0B0B0",
        fontproperties=_arabic_font(),
        zorder=7,
        # خلفية ورا الكلمة، وإلا خط الصفر بيقطعها نصين لأنها بتقع عليه بالظبط.
        bbox={
            "facecolor": "#1A1A1A" if spec.theme.dark_mode else "#FFFFFF",
            "edgecolor": "none",
            "pad": 5,
        },
    )
    return note


def _draw_column_like(
    axes: Axes, x: Sequence[Any], y: Sequence[float], colors: Sequence[str], spec: ChartSpec
) -> int:
    """Bars whose length encodes the value, always from a zero baseline."""
    positions = np.arange(len(x))
    drawn = 0
    for index, (position, value) in enumerate(zip(positions, y, strict=True)):
        colour = colors[index % len(colors)]
        axes.bar(
            position,
            value,
            width=0.62,
            color=colour,
            edgecolor="#1A1A1A" if check_contrast(spec.theme.palette_id) else None,
            linewidth=0.8,
        )
        drawn += 1
    axes.set_xticks(positions)
    axes.set_xticklabels(
        _thin_labels(_tick_text(x, numeric=False)), fontproperties=_arabic_font(), fontsize=9
    )
    axes.axhline(0.0, color="#1A1A1A", linewidth=0.8)
    return drawn


def _draw_line(
    axes: Axes,
    x: Sequence[Any],
    y: Sequence[float],
    colours: Sequence[str],
    spec: ChartSpec,
    *,
    fill: bool,
) -> int:
    """A series over an ordered axis; the marker edge follows the theme."""
    edge = "#E8EAED" if spec.theme.dark_mode else "#1A1A1A"
    positions = np.arange(len(x))
    colour = colours[0]
    style = "-"
    axes.plot(
        positions,
        y,
        color=colour,
        linestyle=style,
        linewidth=1.8,
        marker="o",
        markersize=3.2,
        markeredgecolor=edge,
    )
    if fill:
        axes.fill_between(positions, y, color=colour, alpha=0.22)
    axes.set_xticks(positions)
    axes.set_xticklabels(
        _thin_labels(_tick_text(x, numeric=False)), fontproperties=_arabic_font(), fontsize=9
    )
    return len(y)


def _draw_control_chart(
    axes: Axes, x: Sequence[Any], y: Sequence[float], colours: Sequence[str], spec: ChartSpec
) -> int:
    """Points with a centre line and 3-sigma limits, each labelled on the chart."""
    drawn = _draw_line(axes, x, y, colours, spec, fill=False)
    mean = float(np.mean(y))
    sigma = float(np.std(y, ddof=1)) if len(y) > 1 else 0.0
    upper, lower = mean + 3 * sigma, mean - 3 * sigma
    font = _arabic_font()
    # sigma is the statistical symbol, not a Latin o
    limits = ((mean, "المتوسط"), (upper, "حد أعلى 3σ"), (lower, "حد أدنى 3σ"))
    for value, label in limits:
        axes.axhline(
            value,
            color=colours[1 % len(colours)] if label != "المتوسط" else "#1A1A1A",
            linewidth=1.0,
            linestyle="--",
        )
        axes.annotate(
            shape(label),
            xy=(0.995, value),
            xycoords=("axes fraction", "data"),
            ha="right",
            va="bottom",
            fontsize=8,
            fontproperties=font,
            color="#1A1A1A",
        )
    return drawn


def _draw_waterfall(
    axes: Axes,
    x: Sequence[Any],
    y: Sequence[float],
    colours: Sequence[str],
    spec: ChartSpec,
) -> int:
    """Bars that accumulate, so each step shows what it added or took away."""
    running = 0.0
    gain = colours[0]
    loss = "#D55E00" if not spec.theme.dark_mode else "#F0A050"
    for position, value in enumerate(y):
        colour = gain if value >= 0 else loss
        axes.bar(
            position,
            value,
            bottom=running,
            width=0.62,
            color=colour,
            linewidth=0.6,
            edgecolor="#1A1A1A",
        )
        running += value
    axes.set_xticks(np.arange(len(x)))
    axes.set_xticklabels(
        _thin_labels(_tick_text(x, numeric=False)), fontproperties=_arabic_font(), fontsize=9
    )
    axes.axhline(0.0, color="#1A1A1A", linewidth=0.8)
    return len(y)


def _draw_pareto(
    axes: Axes, x: Sequence[Any], y: Sequence[float], colours: Sequence[str], _spec: ChartSpec
) -> int:
    """Sorted bars plus the cumulative share, the two halves of a Pareto read."""
    order = np.argsort(np.asarray(y, dtype=float))[::-1]
    values = np.asarray(y, dtype=float)[order]
    labels = [x[index] for index in order]
    positions = np.arange(len(values))
    axes.bar(positions, values, color=colours[0], width=0.62, edgecolor="#1A1A1A", linewidth=0.6)
    axes.set_xticks(positions)
    axes.set_xticklabels(
        _tick_text(labels, numeric=False), fontproperties=_arabic_font(), fontsize=9
    )
    twin = axes.twinx()
    total = float(values.sum()) or 1.0
    cumulative = np.cumsum(values) / total * 100.0
    twin.plot(
        positions,
        cumulative,
        color=colours[2 % len(colours)],
        marker="o",
        markersize=3,
        linewidth=1.4,
    )
    twin.set_ylim(0, 105)
    twin.tick_params(colors="#1A1A1A", labelsize=8)
    return len(values)


def _draw_heatmap(axes: Axes, frame: Any, spec: ChartSpec) -> int:
    """A magnitude grid, coloured along a sequential ramp, never a rainbow."""
    x_field = spec.encoding[Channel.X].field
    y_field = spec.encoding[Channel.Y].field
    value_field = spec.encoding[Channel.COLOR].field
    pivot = frame.pivot_table(index=y_field, columns=x_field, values=value_field, aggfunc="sum")
    values = pivot.to_numpy(dtype=float)
    axes.imshow(values, aspect="auto", cmap="Blues")
    axes.set_xticks(np.arange(len(pivot.columns)))
    axes.set_xticklabels(
        _tick_text(list(pivot.columns), numeric=False), fontproperties=_arabic_font(), fontsize=9
    )
    axes.set_yticks(np.arange(len(pivot.index)))
    axes.set_yticklabels(
        _tick_text(list(pivot.index), numeric=False), fontproperties=_arabic_font(), fontsize=9
    )
    return int(values.size)


def _draw_box(axes: Axes, frame: Any, spec: ChartSpec, *, violin: bool) -> int:
    """A distribution per category, so spread is visible and not just the mean."""
    x_field = spec.encoding[Channel.X].field
    y_field = spec.encoding[Channel.Y].field
    groups = [
        frame.loc[frame[x_field] == key, y_field].to_numpy(dtype=float)
        for key in frame[x_field].unique()
    ]
    positions = np.arange(len(groups))
    colour = categorical(spec.theme.palette_id, 1)[0]
    if violin:
        parts = axes.violinplot(groups, positions=positions, showmedians=True, widths=0.7)
        for body in cast("list[Any]", parts["bodies"]):
            body.set_alpha(0.7)
            body.set_facecolor(colour)
    else:
        boxes = axes.boxplot(groups, positions=positions, widths=0.5, patch_artist=True)
        for patch in boxes["boxes"]:
            patch.set_facecolor(colour)
    axes.set_xticks(positions)
    axes.set_xticklabels(
        _tick_text(list(frame[x_field].unique()), numeric=False),
        fontproperties=_arabic_font(),
        fontsize=9,
    )
    return sum(len(group) for group in groups)


def _draw_gauge(axes: Axes, value: float, spec: ChartSpec) -> int:
    """One number against its declared range, with the number printed."""
    domain = None
    for scale in spec.scales:
        if scale.channel.value == "y" and scale.domain is not None:
            domain = scale.domain
    low, high = (domain[0], domain[1]) if domain else (0.0, 100.0)
    if high <= low:
        raise RenderError("gauge needs an increasing domain")
    share = min(max((value - low) / (high - low), 0.0), 1.0)
    axes.set_xlim(0, 1)
    axes.set_ylim(0, 1)
    axes.axis("off")
    axes.barh(0.5, 1.0, height=0.25, color="#E0E0E0", edgecolor="#1A1A1A", linewidth=0.6)
    axes.barh(
        0.5,
        share,
        height=0.25,
        color=categorical(spec.theme.palette_id, 1)[0],
        edgecolor="#1A1A1A",
        linewidth=0.6,
    )
    axes.text(0.5, 0.15, format_number(value, places=2), ha="center", fontsize=16, color="#1A1A1A")
    return 1


def _draw_funnel(
    axes: Axes, x: Sequence[Any], y: Sequence[float], colours: Sequence[str], _spec: ChartSpec
) -> int:
    """Stages that narrow, drawn widest first with the value on each stage."""
    values = np.asarray(y, dtype=float)
    positions = np.arange(len(values))
    for index, value in enumerate(values):
        width = value / (values.max() or 1.0)
        axes.barh(
            index,
            width,
            height=0.6,
            color=colours[index % len(colours)],
            edgecolor="#1A1A1A",
            linewidth=0.6,
        )
        axes.text(width + 0.02, index, format_number(value, places=0), va="center", fontsize=8)
    axes.set_yticks(positions)
    axes.set_yticklabels(
        _thin_labels(_tick_text(x, numeric=False)), fontproperties=_arabic_font(), fontsize=9
    )
    axes.invert_yaxis()
    return len(values)


def _draw_candlestick(axes: Axes, frame: Any, spec: ChartSpec) -> int:
    """Open, high, low, close per period, from the four declared columns."""
    x_field = spec.encoding[Channel.X].field
    y_field = spec.encoding[Channel.Y].field
    detail = spec.encoding.get(Channel.DETAIL)
    if detail is None:
        raise RenderError("candlestick needs a detail column holding open/high/low/close")
    rows = frame[y_field].tolist()
    if not isinstance(rows[0], (list, tuple)) or len(rows[0]) != OHLC_COLUMNS:
        raise RenderError(
            "candlestick detail must be four columns per row (open, high, low, close)"
        )
    for index, (opened, high, low, closed) in enumerate(rows):
        colour = "#009E73" if closed >= opened else "#D55E00"
        axes.vlines(index, low, high, color="#1A1A1A", linewidth=0.8)
        axes.bar(
            index,
            abs(closed - opened) or 0.001,
            bottom=min(opened, closed),
            width=0.5,
            color=colour,
        )
    axes.set_xticks(np.arange(len(rows)))
    axes.set_xticklabels(
        _tick_text(frame[x_field].tolist(), numeric=False),
        fontproperties=_arabic_font(),
        fontsize=9,
    )
    return len(rows)


def _draw_gantt(axes: Axes, frame: Any, spec: ChartSpec) -> int:
    """Tasks as spans: start on x, duration as width."""
    x_field = spec.encoding[Channel.X].field
    y_field = spec.encoding[Channel.Y].field
    starts = frame[x_field].tolist()
    durations = frame[y_field].tolist()
    for index, (start, duration) in enumerate(zip(starts, durations, strict=True)):
        axes.barh(
            index,
            float(duration),
            left=float(start),
            height=0.5,
            color=categorical(spec.theme.palette_id, 1)[0],
        )
    axes.set_yticks(np.arange(len(starts)))
    axes.set_yticklabels(
        [shape(str(value)) for value in starts], fontproperties=_arabic_font(), fontsize=8
    )
    return len(starts)


def _draw_pie(
    axes: Axes,
    labels: Sequence[str],
    values: Sequence[float],
    colours: Sequence[str],
    spec: ChartSpec,
    *,
    donut: bool,
    money: bool = False,
) -> int:
    """Draw slices of one whole, with a legend and the total in the middle."""
    font = _arabic_font()
    theme = spec.theme
    ink = "#E8EAED" if theme.dark_mode else "#16202C"
    wedges, _texts = axes.pie(
        [float(value) for value in values],
        colors=[colours[index % len(colours)] for index in range(len(values))],
        startangle=90,
        counterclock=theme.direction == "ltr",
        wedgeprops={"width": 0.42, "linewidth": 1.2, "edgecolor": "none"} if donut else None,
    )
    if donut:
        total = sum(float(value) for value in values)
        axes.text(
            0,
            0,
            # The centre says the total, so it carries the cents: rounding it to a
            # whole number turned a total of 1.5 into «2» and 1,234.56 into «1,235».
            # Money always shows two decimals, a count never shows a decimal point.
            format_number(total, places=2) if money else thousands(total),
            ha="center",
            va="center",
            fontproperties=font,
            fontsize=13,
            color=ink,
            fontweight="bold",
        )
        axes.text(
            0,
            -0.16,
            shape("إجمالي المصروفات", direction=theme.direction),
            ha="center",
            va="center",
            fontproperties=font,
            fontsize=8,
            color=ink,
        )
    axes.legend(
        wedges,
        [shape(str(label), direction=theme.direction) for label in labels],
        loc="center left",
        bbox_to_anchor=(1.0, 0.5),
        frameon=False,
        prop=font,
        fontsize=8,
        labelcolor=ink,
    )
    axes.set_aspect("equal")
    # A pie has no axes: leaving them on drew stray value ticks beside the legend.
    axes.set_axis_off()
    return len(wedges)


def render(  # noqa: PLR0912, PLR0915 - one dispatch over every mark type
    spec: ChartSpec,
    rows: Any,
    path: str | Path,
    *,
    fmt: str = "png",
    size: tuple[float, float] = (CHART_WIDTH_INCHES, CHART_HEIGHT_INCHES),
    dpi: int = CHART_DPI,
    strict: bool = True,
    style: ChartStyle | None = None,
) -> RenderResult:
    """Draw one chart and write it to ``path``.

    ``strict`` refuses a chart that fails an error-level lint rule; with it off
    the same findings come back as warnings, which is only useful for inspecting
    a deliberately bad chart. ``style`` paints the chart from the design tokens
    instead of the renderer's own defaults.
    """
    if spec.mark not in SUPPORTED_MARKS:
        reason = UNSUPPORTED_REASON.get(spec.mark, "no renderer")
        raise RenderError(f"mark {spec.mark.value!r} cannot be drawn: {reason}")
    frame = _frame(rows)
    values = frame[spec.encoding[Channel.Y].field].tolist() if Channel.Y in spec.encoding else None
    numeric_values = (
        [float(value) for value in values]
        if values and all(isinstance(v, (int, float)) for v in values)
        else None
    )
    issues = assert_clean(spec, values=numeric_values) if strict else ()
    warnings = tuple(issues)

    frame, spec, reduction = _reduce_large(frame, spec)
    frame, aggregation_labels = _aggregate(frame, spec)
    cap = CategoryCap(drawn=len(frame), total_categories=len(frame))
    if (
        spec.mark in CAPPED_MARKS
        and not reduction
        and Channel.X in spec.encoding
        and Channel.Y in spec.encoding
    ):
        frame, cap = cap_categories(
            frame,
            spec.encoding[Channel.X].field,
            spec.encoding[Channel.Y].field,
        )
        if cap.applied:
            aggregation_labels.append(f"top {cap.limit} + {OTHER_LABEL}")
    font = _arabic_font()
    figure: Figure
    figure, axes = plt.subplots(figsize=size, dpi=dpi)
    try:
        axis_titles = _style_axis(axes, spec, font, style)

        colours = (
            style.colours
            if style is not None and style.colours
            else categorical(spec.theme.palette_id, 8)
        )
        if Channel.COLOR not in spec.encoding:
            # one measure, one colour: a rainbow of bars encodes nothing
            colours = (colours[0],)
        theme = spec.theme
        title = spec.title_ar if theme.direction == "rtl" else spec.title_en
        if style is None or style.show_title:
            figure.suptitle(
                shape(title, direction=theme.direction),
                fontproperties=font,
                fontsize=TITLE_POINTS,
                color="#1A1A1A" if not theme.dark_mode else "#E8EAED",
            )

        drawn = 0
        drawn_values: list[float] = []
        written_values: tuple[str, ...] = ()
        flat_note = ""
        category_labels: list[str] = []
        if spec.mark in (MarkType.COLUMN,):
            x = frame[spec.encoding[Channel.X].field].tolist()
            y = frame[spec.encoding[Channel.Y].field].astype(float).tolist()
            drawn = _draw_column_like(axes, x, y, colours, spec)
            drawn_values = [float(value) for value in y]
            # رسم كله أصفار: الجملة في النص بتغني عن اتناشر صفر على الاتناشر عمود،
            # والصفوف دي كانت بتلزق في عنوان المحور كمان.
            if spec.show_values and any(drawn_values):
                _expand_for_labels(axes, drawn_values)
                written_values = _write_value_labels(
                    axes,
                    [float(position) for position in range(len(y))],
                    [float(value) for value in y],
                    spec,
                )
            category_labels = [str(value) for value in x]
        elif spec.mark in (MarkType.PIE, MarkType.DONUT):
            slices = frame[spec.encoding[Channel.COLOR].field].astype(str).tolist()
            weights = frame[spec.encoding[Channel.SIZE].field].astype(float).tolist()
            drawn = _draw_pie(
                axes,
                slices,
                weights,
                categorical(spec.theme.palette_id, len(slices)),
                spec,
                donut=spec.mark is MarkType.DONUT,
                money=_is_money_column(frame, spec.encoding[Channel.SIZE].field),
            )
            category_labels = [str(value) for value in slices]
            drawn_values = [float(value) for value in weights]
        elif spec.mark is MarkType.BAR:
            x = frame[spec.encoding[Channel.X].field].tolist()
            y = frame[spec.encoding[Channel.Y].field].astype(float).tolist()
            positions = np.arange(len(y))
            axes.barh(positions, y, color=colours[0], edgecolor="#1A1A1A", linewidth=0.6)
            axes.set_yticks(positions)
            axes.set_yticklabels(
                _thin_labels([shape(str(value)) for value in x]), fontproperties=font, fontsize=9
            )
            axes.invert_yaxis()
            if spec.show_values and any(y):
                written_values = _write_bar_value_labels(
                    axes,
                    [float(position) for position in positions],
                    [float(value) for value in y],
                    spec,
                )
            drawn = len(y)
            drawn_values = [float(value) for value in y]
            category_labels = [str(value) for value in x]
        elif spec.mark in (MarkType.LINE, MarkType.AREA):
            x = frame[spec.encoding[Channel.X].field].tolist()
            y = frame[spec.encoding[Channel.Y].field].astype(float).tolist()
            drawn = _draw_line(axes, x, y, colours, spec, fill=spec.mark is MarkType.AREA)
            drawn_values = [float(value) for value in y]
            category_labels = [str(value) for value in x]
        elif spec.mark is MarkType.POINT and reduction == "density":
            x_cells = frame[spec.encoding[Channel.X].field].to_numpy()
            y_cells = frame[spec.encoding[Channel.Y].field].to_numpy()
            counts = frame["count"].to_numpy()
            cloud = axes.scatter(
                x_cells, y_cells, c=counts, s=14, cmap="viridis", norm=LogNorm(), linewidths=0
            )
            # the value axis sits on the right in an RTL chart; the scale goes opposite
            colorbar = figure.colorbar(
                cloud,
                ax=axes,
                pad=0.02,
                fraction=0.04,
                location="left" if spec.theme.direction == "rtl" else "right",
            )
            colorbar.set_label(shape("عدد الصفوف في الخلية"), fontproperties=font)
            drawn = len(x_cells)
            drawn_values = [float(value) for value in y_cells]
        elif spec.mark is MarkType.POINT:
            x = frame[spec.encoding[Channel.X].field].tolist()
            y = frame[spec.encoding[Channel.Y].field].astype(float).to_numpy()
            axes.scatter(
                np.arange(len(y)), y, color=colours[0], s=18, edgecolor="#1A1A1A", linewidth=0.4
            )
            axes.set_xticks(np.arange(len(x)))
            axes.set_xticklabels(
                _thin_labels([shape(str(value)) for value in x]), fontproperties=font, fontsize=9
            )
            drawn = len(y)
            drawn_values = [float(value) for value in y]
            category_labels = [str(value) for value in x]
        elif spec.mark is MarkType.TICK:
            x = frame[spec.encoding[Channel.X].field].astype(float).to_numpy()
            axes.vlines(x, 0, 1, color=colours[0], linewidth=0.9)
            drawn = len(x)
        elif spec.mark is MarkType.HISTOGRAM:
            x = frame[spec.encoding[Channel.X].field].astype(float).to_numpy()
            axes.hist(
                x,
                bins=min(40, max(5, len(x) // 10 or 5)),
                color=colours[0],
                edgecolor="#1A1A1A",
                linewidth=0.4,
            )
            drawn = len(x)
        elif spec.mark is MarkType.HEATMAP:
            drawn = _draw_heatmap(axes, frame, spec)
        elif spec.mark is MarkType.CONTROL_CHART:
            x = frame[spec.encoding[Channel.X].field].tolist()
            y = frame[spec.encoding[Channel.Y].field].astype(float).tolist()
            drawn = _draw_control_chart(axes, x, y, colours, spec)
        elif spec.mark is MarkType.WATERFALL:
            x = frame[spec.encoding[Channel.X].field].tolist()
            y = frame[spec.encoding[Channel.Y].field].astype(float).tolist()
            drawn = _draw_waterfall(axes, x, y, colours, spec)
        elif spec.mark is MarkType.PARETO:
            x = frame[spec.encoding[Channel.X].field].tolist()
            y = frame[spec.encoding[Channel.Y].field].astype(float).tolist()
            drawn = _draw_pareto(axes, x, y, colours, spec)
        elif spec.mark in (MarkType.BOX, MarkType.VIOLIN):
            drawn = _draw_box(axes, frame, spec, violin=spec.mark is MarkType.VIOLIN)
        elif spec.mark is MarkType.GAUGE:
            drawn = _draw_gauge(axes, float(frame[spec.encoding[Channel.Y].field].iloc[0]), spec)
        elif spec.mark is MarkType.FUNNEL:
            x = frame[spec.encoding[Channel.X].field].tolist()
            y = frame[spec.encoding[Channel.Y].field].astype(float).tolist()
            drawn = _draw_funnel(axes, x, y, colours, spec)
        elif spec.mark is MarkType.CANDLESTICK:
            drawn = _draw_candlestick(axes, frame, spec)
        elif spec.mark is MarkType.GANTT:
            drawn = _draw_gantt(axes, frame, spec)
        elif spec.mark in EXTRA_MARK_DRAWERS:
            # Imported here rather than at module scope: marks_extra raises the
            # renderer's own error, so a module-level import would be a cycle.
            from omni.viz import marks_extra  # noqa: PLC0415

            drawer = getattr(marks_extra, EXTRA_MARK_DRAWERS[spec.mark])
            drawn, drawn_values, category_labels = drawer(axes, frame, spec, colours)

        x_inverted = False
        if theme.direction == "rtl" and spec.mark in (
            MarkType.COLUMN,
            MarkType.BAR,
            MarkType.LINE,
            MarkType.AREA,
            MarkType.POINT,
            MarkType.WATERFALL,
            MarkType.PARETO,
        ):
            # RTL reads from the right: the first category sits there, and a horizontal
            # bar's zero baseline sits next to the category labels it belongs to
            axes.invert_xaxis()
            x_inverted = True

        value_axis = axes.xaxis if spec.mark is MarkType.BAR else axes.yaxis
        if style is not None and style.grouped_numbers:
            money_axis = _is_money_column(frame, spec.encoding[Channel.Y].field)
            value_axis.set_major_formatter(
                FuncFormatter(
                    (lambda value, _position: format_number(value, places=2))
                    if money_axis
                    else thousands
                )
            )
            # Grouped labels are wider than bare numbers, so the axis needs
            # fewer of them; without this they overlap into one grey smear.
            value_axis.set_major_locator(MaxNLocator(nbins=4))
        # An axis that names its own format wins over the style's default.
        _apply_label_formats(axes, spec)
        if spec.mark in VALUE_AXIS_MARKS and value_axis.get_scale() == "linear":
            # عدد العلامات بيتحسب من المدى، مش من ارتفاع الرسمة: نفس البيانات
            # كانت بتطلع بعلامتين على رسمة عريضة قصيرة وبخمسة على طويلة.
            limits = axes.get_xlim() if spec.mark is MarkType.BAR else axes.get_ylim()
            ticks = _nice_value_ticks(min(limits), max(limits))
            if drawn_values:
                # اللوحة بترسم بالسلم المشترك، والورقة اللي بتتسلّم للعميل لازم
                # تقرا نفس السلسلة بنفس الأرقام. ده كان للأعمدة بس، والخط
                # والمساحة كانوا بيقروا محور تاني: سلسلة أعلاها ١٢٣٤ كانت
                # بتطلع [500, 1000] على الورق و[0, 250, … 1250] على الشاشة.
                #
                # والسلسلة اللي فيها سالب كانت بتخرج من السلم المشترك خالص
                # (شرط min >= 0) وتاخد سلم تالت غير اللي على الشاشة. دلوقتي
                # `axis_ticks` نفسها بتغطي السالب، فالشرط اتشال.
                ticks = axis_ticks(drawn_values)
                low, high = sorted(limits)
                # المدى بيتوسّع للصفر ولآخر علامة: الخط كان بيبدأ من ٥٠٠
                # فالميل يبان أكبر من حقيقته.
                widened = (min(low, ticks[0]), max(high, ticks[-1]))
                if limits[0] > limits[1]:
                    widened = widened[::-1]
                (axes.set_xlim if spec.mark is MarkType.BAR else axes.set_ylim)(*widened)
            if len(ticks) >= MIN_VALUE_TICKS:
                value_axis.set_ticks(ticks)
        _arabic_period_ticks(axes)
        _value_axis_numbers(axes, spec)
        integrity = integrity_label(spec.integrity, lang="ar" if theme.direction == "rtl" else "en")
        caption_parts = _caption_parts(spec, style, aggregation_labels, integrity)
        if integrity:
            _draw_integrity_notice(
                axes,
                integrity,
                foreground="#E8EAED" if theme.dark_mode else "#1A1A1A",
                background="#101418" if theme.dark_mode else "#FFFFFF",
                side="left" if theme.direction == "rtl" else "right",
            )
        drawn_caption = bool(caption_parts) and (style is None or style.show_caption)
        if drawn_caption:
            figure.text(
                0.01,
                0.015,
                shape(" • ".join(caption_parts), direction="ltr"),
                fontsize=CAPTION_POINTS,
                color="#4A4A4A" if not theme.dark_mode else "#B0B0B0",
                ha="left",
                fontproperties=_arabic_font(),
            )
        if drawn_values and not any(drawn_values):
            flat_note = _say_flat(axes, spec)
        rect = (0, 0.04, 1, 0.95) if drawn_caption else (0, 0, 1, 1)
        figure.tight_layout(rect=rect)

        boxes: list[tuple[str, tuple[float, float, float, float]]] = []
        if spec.mark in (MarkType.LINE, MarkType.AREA, MarkType.POINT) and drawn_values:
            # A line or a point has no bar to outline, so the box marks the vertex.
            figure_height = figure.bbox.height
            for index, value in enumerate(drawn_values):
                x_px, y_px = axes.transData.transform((index, value))
                y_px = figure_height - y_px
                boxes.append(
                    (
                        category_labels[index] if index < len(category_labels) else "",
                        (
                            round(float(x_px) - 7.0, 2),
                            round(float(y_px) - 7.0, 2),
                            round(float(x_px) + 7.0, 2),
                            round(float(y_px) + 7.0, 2),
                        ),
                    )
                )
        elif spec.mark in (MarkType.COLUMN, MarkType.BAR) and axes.patches:
            renderer = cast(Any, figure.canvas).get_renderer()
            figure_height = figure.bbox.height
            for index, patch in enumerate(axes.patches):
                extent = patch.get_window_extent(renderer)
                label = category_labels[index] if index < len(category_labels) else ""
                boxes.append(
                    (
                        label,
                        (
                            round(float(extent.x0), 2),
                            round(float(figure_height - extent.y1), 2),
                            round(float(extent.x1), 2),
                            round(float(figure_height - extent.y0), 2),
                        ),
                    )
                )

        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        face = figure.get_facecolor()
        if style is not None and style.background is None:
            face = "none"
        save_kwargs: dict[str, Any] = {"dpi": dpi, "facecolor": face}
        if fmt in ("png",):
            save_kwargs["metadata"] = {"Software": "OmniAnalyzer"}
        figure.savefig(target, format=fmt, **save_kwargs)
        plt.close(figure)
        width_px = round(size[0] * dpi)
        height_px = round(size[1] * dpi)
        return RenderResult(
            path=target,
            fmt=fmt,
            width_px=width_px,
            height_px=height_px,
            marks_drawn=drawn,
            warnings=warnings,
            values=tuple(drawn_values),
            direction=theme.direction,
            x_inverted=x_inverted,
            integrity_text=" • ".join(caption_parts),
            tick_labels=tuple(label.get_text() for label in axes.get_xticklabels()),
            value_axis_side="right"
            if theme.direction == "rtl" and spec.mark in VALUE_AXIS_MARKS
            else "left",
            axis_titles=tuple(sorted(axis_titles.items())),
            value_labels=written_values,
            flat_note=flat_note,
            value_range=(float(axes.get_ylim()[0]), float(axes.get_ylim()[1])),
            value_ticks=tuple(float(value) for value in _value_axis(axes, spec).get_ticklocs()),
            value_tick_labels=tuple(
                label.get_text() for label in _value_axis(axes, spec).get_ticklabels()
            ),
            boxes=tuple(boxes),
            aggregation=cap,
        )
    finally:
        # A render that raises before its savefig must not leave the figure
        # registered with pyplot for the life of the process.
        plt.close(figure)
