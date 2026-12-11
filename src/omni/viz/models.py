"""Chart specification: every chart is data, not code.

Why a spec instead of plotting calls: a chart must be reproducible, versionable,
diffable, exportable and auditable. The spec therefore pins four things that a
plotting call usually loses:

1. **the data**: dataset id, dataset content hash and query hash;
2. **the transformation**: aggregation, binning and downsampling are declared,
   never implicit;
3. **the integrity statement**: when points are aggregated or downsampled, or an
   axis is broken, the spec must say so and the label must say so;
4. **the presentation**: theme, palette and text direction, so an Arabic RTL
   chart renders the same on every machine.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated, Literal, Self

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    model_validator,
)

from omni.core.ids import canonical_json, sha256_hex

Sha256Hex = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]

#: A numeric domain has a lower and an upper bound.
DOMAIN_BOUNDS: int = 2


class _Record(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", validate_assignment=True)


class MarkType(StrEnum):
    """Supported mark types. Phase 12 implements rendering; Phase 0 fixes the set."""

    BAR = "bar"
    COLUMN = "column"
    LINE = "line"
    AREA = "area"
    POINT = "point"
    TICK = "tick"
    BOX = "box"
    VIOLIN = "violin"
    HEATMAP = "heatmap"
    TREEMAP = "treemap"
    SUNBURST = "sunburst"
    SANKEY = "sankey"
    WATERFALL = "waterfall"
    FUNNEL = "funnel"
    RADAR = "radar"
    GAUGE = "gauge"
    BULLET = "bullet"
    PARETO = "pareto"
    CONTROL_CHART = "control_chart"
    CANDLESTICK = "candlestick"
    GANTT = "gantt"
    MAP = "map"
    NETWORK = "network"
    CALENDAR_HEATMAP = "calendar_heatmap"
    SMALL_MULTIPLES = "small_multiples"
    HISTOGRAM = "histogram"
    PIE = "pie"
    DONUT = "donut"


class Channel(StrEnum):
    """Encoding channels of the grammar."""

    X = "x"
    Y = "y"
    COLOR = "color"
    SIZE = "size"
    SHAPE = "shape"
    OPACITY = "opacity"
    ROW = "row"
    COLUMN = "column"
    TEXT = "text"
    TOOLTIP = "tooltip"
    DETAIL = "detail"
    ANGLE = "angle"
    RADIUS = "radius"
    GEO = "geo"


class ScaleType(StrEnum):
    """Scale types."""

    LINEAR = "linear"
    LOG = "log"
    TIME = "time"
    BAND = "band"
    ORDINAL = "ordinal"
    QUANTILE = "quantile"
    SYMLOG = "symlog"


class Aggregate(StrEnum):
    """Aggregate functions permitted in an encoding or a transform."""

    SUM = "sum"
    MEAN = "mean"
    MEDIAN = "median"
    MIN = "min"
    MAX = "max"
    COUNT = "count"
    COUNT_DISTINCT = "count_distinct"
    STDDEV = "stddev"
    VAR = "var"
    P01 = "p01"
    P05 = "p05"
    P95 = "p95"
    P99 = "p99"


class TransformType(StrEnum):
    """Declared data transformations applied before marks are drawn."""

    AGGREGATE = "aggregate"
    BIN = "bin"
    FILTER = "filter"
    WINDOW = "window"
    DOWNSAMPLE_LTTB = "downsample_lttb"
    HEXBIN = "hexbin"
    CALCULATE = "calculate"
    PIVOT_LONGER = "pivot_longer"


class FieldRef(_Record):
    """A column reference with an optional aggregate."""

    field: str = Field(min_length=1, max_length=200)
    dtype: str = Field(min_length=1, max_length=40)
    aggregate: Aggregate | None = None
    #: اسم العمود اللي القارئ شايفه في الجدول. التعبير الداخلي (`sum(amount)`)
    #: مش اسم: الجملة اللي على الرسم بتتكوّن من الاسم ده مع كلمة التجميع.
    label_ar: str | None = Field(default=None, max_length=200)
    label_en: str | None = Field(default=None, max_length=200)


class DataRef(_Record):
    """The exact dataset slice a chart was built from."""

    dataset_id: str = Field(min_length=1, max_length=200)
    dataset_hash: Sha256Hex
    query_id: str | None = Field(default=None, max_length=200)
    row_count: int = Field(ge=0)
    columns: list[str] = Field(min_length=1)
    #: اسم المجموعة كما بيعرضه البرنامج. `dataset:audit` معرّف داخلي، مش اسم.
    label_ar: str | None = Field(default=None, max_length=200)
    label_en: str | None = Field(default=None, max_length=200)


class Downsampling(_Record):
    """How a large series was reduced before drawing."""

    method: Literal["lttb", "hexbin", "bin"] = "lttb"
    target_points: int = Field(gt=0, le=10_000_000)
    source_points: int = Field(gt=0)


class Transform(_Record):
    """One declared transformation."""

    type: TransformType
    params: dict[str, str] = Field(default_factory=dict)


class Scale(_Record):
    """A scale definition for one channel."""

    channel: Channel
    type: ScaleType
    domain: list[float] | None = None
    nice: bool = True
    zero: bool = False
    clamp: bool = False
    padding: float = Field(default=0.0, ge=0.0, le=1.0)

    @model_validator(mode="after")
    def _log_domain_positive(self) -> Self:
        if self.type is ScaleType.LOG and self.domain is not None:
            if len(self.domain) != DOMAIN_BOUNDS:
                raise ValueError("log scale domain must have exactly two values")
            if any(value <= 0 for value in self.domain):
                raise ValueError("log scale domain must be strictly positive")
            if self.domain[1] <= self.domain[0]:
                raise ValueError("log scale domain must be increasing")
        return self


class AxisTruncation(_Record):
    """Whether an axis starts at zero, and if not, why."""

    policy: Literal["zero", "full_range", "explicit_break"] = "zero"
    break_reason: str | None = Field(default=None, max_length=500)
    declared_in_label: bool = False

    @model_validator(mode="after")
    def _break_must_be_declared(self) -> Self:
        if self.policy == "explicit_break":
            if not self.break_reason:
                raise ValueError("explicit_break requires break_reason")
            if not self.declared_in_label:
                raise ValueError(
                    "explicit_break requires declared_in_label=True; a broken axis that is "
                    "not labelled is a manipulated chart"
                )
        return self


class Axis(_Record):
    """Axis presentation."""

    channel: Channel
    title_ar: str = Field(min_length=1, max_length=200)
    title_en: str = Field(min_length=1, max_length=200)
    gridlines: bool = True
    label_format: str | None = Field(default=None, max_length=100)
    truncation: AxisTruncation = Field(default_factory=AxisTruncation)


class Legend(_Record):
    """Legend presentation."""

    visible: bool = True
    position: Literal["right", "left", "top", "bottom", "none"] = "right"
    title_ar: str | None = Field(default=None, max_length=200)
    title_en: str | None = Field(default=None, max_length=200)


class Theme(_Record):
    """Visual theme, including text direction and palette."""

    palette_id: str = Field(
        default="okabe_ito",
        max_length=60,
        description="colour-blind-safe palette identifier; see docs/chart-spec.md",
    )
    dark_mode: bool = False
    font_arabic: str = Field(default="Noto Naskh Arabic", max_length=100)
    font_latin: str = Field(default="Inter", max_length=100)
    direction: Literal["rtl", "ltr"] = "rtl"


class Integrity(_Record):
    """What the chart did to the data, stated so it can be shown on the chart."""

    aggregated: bool = False
    aggregation_labels: list[str] = Field(default_factory=list)
    downsampling: Downsampling | None = None
    plotted_row_count: int | None = Field(default=None, ge=0)
    source_row_count: int | None = Field(default=None, ge=0)
    provenance_required: bool = True

    @model_validator(mode="after")
    def _counts_consistent(self) -> Self:
        if (
            self.plotted_row_count is not None
            and self.source_row_count is not None
            and self.plotted_row_count > self.source_row_count
        ):
            raise ValueError("plotted_row_count cannot exceed source_row_count")
        if self.aggregated and not self.aggregation_labels:
            raise ValueError("aggregated charts must list their aggregation_labels")
        if self.downsampling is not None:
            if self.plotted_row_count is None:
                raise ValueError("downsampled charts must record plotted_row_count")
            if self.downsampling.target_points > self.downsampling.source_points:
                raise ValueError("downsample target_points cannot exceed source_points")
        return self


#: Channels each mark type requires. Kept explicit so a spec cannot render a
#: meaningless chart (a bar chart with no measure, a map with no geometry).
_REQUIRED_CHANNELS: dict[MarkType, frozenset[Channel]] = {
    MarkType.BAR: frozenset({Channel.X, Channel.Y}),
    MarkType.COLUMN: frozenset({Channel.X, Channel.Y}),
    MarkType.LINE: frozenset({Channel.X, Channel.Y}),
    MarkType.AREA: frozenset({Channel.X, Channel.Y}),
    MarkType.POINT: frozenset({Channel.X, Channel.Y}),
    MarkType.TICK: frozenset({Channel.X}),
    MarkType.PIE: frozenset({Channel.COLOR, Channel.SIZE}),
    MarkType.DONUT: frozenset({Channel.COLOR, Channel.SIZE}),
    MarkType.BOX: frozenset({Channel.X, Channel.Y}),
    MarkType.VIOLIN: frozenset({Channel.X, Channel.Y}),
    MarkType.HEATMAP: frozenset({Channel.X, Channel.Y, Channel.COLOR}),
    MarkType.TREEMAP: frozenset({Channel.SIZE, Channel.COLOR}),
    MarkType.SUNBURST: frozenset({Channel.COLOR, Channel.SIZE}),
    MarkType.SANKEY: frozenset({Channel.DETAIL}),
    MarkType.WATERFALL: frozenset({Channel.X, Channel.Y}),
    MarkType.FUNNEL: frozenset({Channel.X, Channel.Y}),
    MarkType.RADAR: frozenset({Channel.X, Channel.Y}),
    MarkType.GAUGE: frozenset({Channel.Y}),
    MarkType.BULLET: frozenset({Channel.Y}),
    MarkType.PARETO: frozenset({Channel.X, Channel.Y}),
    MarkType.CONTROL_CHART: frozenset({Channel.X, Channel.Y}),
    MarkType.CANDLESTICK: frozenset({Channel.X, Channel.Y}),
    MarkType.GANTT: frozenset({Channel.X, Channel.Y}),
    MarkType.MAP: frozenset({Channel.GEO}),
    MarkType.NETWORK: frozenset({Channel.DETAIL}),
    MarkType.CALENDAR_HEATMAP: frozenset({Channel.X, Channel.COLOR}),
    MarkType.SMALL_MULTIPLES: frozenset({Channel.ROW, Channel.COLUMN}),
    MarkType.HISTOGRAM: frozenset({Channel.X}),
}


class ChartSpec(_Record):
    """A complete, reproducible chart definition."""

    schema_version: Literal["1.0"] = "1.0"
    chart_id: str = Field(min_length=1, max_length=200)
    title_ar: str = Field(min_length=1, max_length=300)
    title_en: str = Field(min_length=1, max_length=300)
    subtitle_ar: str | None = Field(default=None, max_length=300)
    mark: MarkType
    data: DataRef
    encoding: dict[Channel, FieldRef] = Field(min_length=1)
    transforms: list[Transform] = Field(default_factory=list)
    scales: list[Scale] = Field(default_factory=list)
    axes: list[Axis] = Field(default_factory=list)
    #: اكتب قيمة كل عمود عند نهايته. مقفول افتراضيًا: الشاشة فيها hover، والزحمة
    #: على الرسم التفاعلي بتضر. التقارير اللي بتتطبع بتفتحه، لأن محدش بيعمل hover
    #: على ورقة، والرقم على العمود هو اللي بيخلي القارئ يتحقق من الصورة.
    show_values: bool = False
    legend: Legend = Field(default_factory=Legend)
    integrity: Integrity = Field(default_factory=Integrity)
    theme: Theme = Field(default_factory=Theme)
    created_at: AwareDatetime
    provenance_node_id: str = Field(min_length=1)

    @model_validator(mode="after")
    def _required_channels(self) -> Self:
        required = _REQUIRED_CHANNELS[self.mark]
        missing = sorted(channel.value for channel in required - set(self.encoding))
        if missing:
            raise ValueError(f"mark {self.mark.value!r} requires channels {missing}")
        return self

    @model_validator(mode="after")
    def _encoding_fields_exist(self) -> Self:
        known = set(self.data.columns)
        for channel, ref in self.encoding.items():
            if ref.field not in known:
                raise ValueError(
                    f"channel {channel.value!r} references unknown column {ref.field!r}"
                )
        return self

    @model_validator(mode="after")
    def _aggregate_is_declared(self) -> Self:
        uses_aggregate = any(ref.aggregate is not None for ref in self.encoding.values())
        transform_aggregate = any(t.type is TransformType.AGGREGATE for t in self.transforms)
        if (uses_aggregate or transform_aggregate) and not self.integrity.aggregated:
            raise ValueError(
                "chart aggregates data but integrity.aggregated is False; "
                "an unlabelled aggregate is a hidden transformation"
            )
        if self.integrity.aggregated and not (uses_aggregate or transform_aggregate):
            raise ValueError("integrity.aggregated is True but no aggregation is declared")
        return self

    @model_validator(mode="after")
    def _downsample_is_declared(self) -> Self:
        declared = any(t.type is TransformType.DOWNSAMPLE_LTTB for t in self.transforms)
        if declared and self.integrity.downsampling is None:
            raise ValueError(
                "downsample_lttb transform present but integrity.downsampling is missing; "
                "a chart that drops points must say so"
            )
        if self.integrity.downsampling is not None and not declared:
            raise ValueError("integrity.downsampling set but no downsampling transform declared")
        return self

    @model_validator(mode="after")
    def _scales_reference_encoded_channels(self) -> Self:
        for scale in self.scales:
            if scale.channel not in self.encoding:
                raise ValueError(
                    f"scale defined for channel {scale.channel.value!r} that is not encoded"
                )
        return self

    @model_validator(mode="after")
    def _axes_reference_encoded_channels(self) -> Self:
        for axis in self.axes:
            if axis.channel not in self.encoding:
                raise ValueError(
                    f"axis defined for channel {axis.channel.value!r} that is not encoded"
                )
        return self

    @property
    def content_hash(self) -> str:
        """SHA-256 over the canonical form of this spec."""
        return sha256_hex(canonical_json(self.model_dump(mode="json")))
