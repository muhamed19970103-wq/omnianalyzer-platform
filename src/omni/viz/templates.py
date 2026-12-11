"""Six dashboards, one per profession, built from a declared dataset contract.

A template is not a picture: it is a set of charts with the columns they need
named up front. Building one against a dataset that lacks a column fails with the
column name, rather than drawing an empty panel nobody notices.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime

from omni.viz.dashboard import (
    GRID_COLUMNS,
    Dashboard,
    DrillThrough,
    FilterControl,
    LayoutItem,
    Parameter,
    Widget,
    WidgetKind,
)
from omni.viz.models import (
    Aggregate,
    Axis,
    Channel,
    ChartSpec,
    DataRef,
    FieldRef,
    Integrity,
    Legend,
    MarkType,
    Scale,
    ScaleType,
    Theme,
)
from omni.viz.shaping import aggregate_label

__all__ = ["PROFESSIONS", "DatasetContract", "build", "required_columns"]


@dataclass(frozen=True)
class DatasetContract:
    """What a template needs to know about the data it will chart."""

    dataset_id: str
    dataset_hash: str
    columns: tuple[str, ...]
    row_count: int
    #: اسم المجموعة كما بيعرضه البرنامج؛ `dataset_id` معرّف داخلي.
    label_ar: str | None = None
    label_en: str | None = None


#: Columns each profession's template reads. Declared here so a caller can check
#: a dataset before building anything.
CONTRACTS: dict[str, tuple[str, ...]] = {
    "audit_overview": ("finding_type", "severity", "amount", "period"),
    "tax_reconciliation": ("period", "declared", "assessed", "difference"),
    "financial_statements": ("line_item", "current", "prior"),
    "executive_kpi": ("period", "revenue", "target"),
    "engineering_spc": ("sample", "measurement"),
    "data_science_eda": ("feature", "value", "target"),
}

PROFESSIONS: tuple[str, ...] = tuple(CONTRACTS)

#: The instant a template pins into every spec, so two builds of the same
#: template hash the same.
FIXED_STAMP = datetime(2026, 12, 8, tzinfo=UTC)


def required_columns(profession: str) -> tuple[str, ...]:
    """The columns a profession's template reads."""
    if profession not in CONTRACTS:
        raise KeyError(f"unknown profession {profession!r}; known: {', '.join(PROFESSIONS)}")
    return CONTRACTS[profession]


def _spec(
    contract: DatasetContract,
    *,
    chart_id: str,
    title_ar: str,
    title_en: str,
    mark: MarkType,
    encoding: dict[Channel, FieldRef],
    x_title: tuple[str, str],
    y_title: tuple[str, str],
    theme: Theme,
    aggregated: bool = False,
    labels: list[str] | None = None,
    scales: list[Scale] | None = None,
) -> ChartSpec:
    """Build one chart spec with the dashboard's data contract."""
    y_ref = encoding.get(Channel.Y)
    if y_ref is not None:
        # اسم العمود اللي القارئ شايفه بيجي مع العمود، فاللي بيتكتب على الرسم
        # («مجموع المبلغ») بيتكوّن من الاسم ده ومن التجميع، مش من `sum(amount)`.
        encoding = dict(encoding)
        encoding[Channel.Y] = y_ref.model_copy(
            update={
                "label_ar": y_ref.label_ar or (y_title[0] or y_ref.field),
                "label_en": y_ref.label_en or (y_title[1] or y_ref.field),
            }
        )
        y_ref = encoding[Channel.Y]
    lang = "ar" if theme.direction == "rtl" else "en"
    if labels is None and aggregated and y_ref is not None and y_ref.aggregate is not None:
        name = (y_ref.label_ar if lang == "ar" else y_ref.label_en) or y_ref.field
        labels = [aggregate_label(y_ref.aggregate, name, lang=lang)]
    axes = [
        Axis(channel=Channel.X, title_ar=x_title[0] or "المحور", title_en=x_title[1] or "Axis"),
        Axis(channel=Channel.Y, title_ar=y_title[0] or "المحور", title_en=y_title[1] or "Axis"),
    ]
    axes = [axis for axis in axes if axis.channel in encoding]
    return ChartSpec(
        chart_id=chart_id,
        title_ar=title_ar,
        title_en=title_en,
        mark=mark,
        data=DataRef(
            dataset_id=contract.dataset_id,
            dataset_hash=contract.dataset_hash,
            row_count=contract.row_count,
            columns=list(contract.columns),
            label_ar=contract.label_ar,
            label_en=contract.label_en,
        ),
        encoding=encoding,
        scales=scales or [],
        axes=axes,
        legend=Legend(visible=False, position="none"),
        integrity=Integrity(
            aggregated=aggregated,
            aggregation_labels=labels or (["sum"] if aggregated else []),
            plotted_row_count=contract.row_count,
            source_row_count=contract.row_count,
        ),
        theme=theme,
        # القالب ده هو اللي بيتطبع في التقارير: الورقة مفيهاش مؤشر يقرا الرقم،
        # فالرقم بيتكتب فوق كل عمود.
        show_values=True,
        created_at=FIXED_STAMP,
        provenance_node_id=contract.dataset_id,
    )


def _layout(rows: list[list[tuple[str, int]]]) -> list[LayoutItem]:
    """Place widgets row by row: each entry is (widget id, width in columns)."""
    items: list[LayoutItem] = []
    for row_index, row in enumerate(rows):
        column = 0
        for widget_id, width in row:
            items.append(
                LayoutItem(
                    widget_id=widget_id, column=column, row=row_index * 8, width=width, height=8
                )
            )
            column += width
        if column > GRID_COLUMNS:
            raise ValueError(
                f"layout row {row_index} needs {column} columns; the grid has {GRID_COLUMNS}"
            )
    return items


def _drill(target: str, mapping: dict[str, str]) -> DrillThrough:
    """A click that opens the rows behind a mark."""
    return DrillThrough(
        target_widget_id=target,
        mapping=mapping,
        label_ar="اعرض الصفوف المصدرية",
        label_en="open the source rows",
    )


TITLES: dict[str, tuple[str, str]] = {
    "audit_overview": ("نظرة عامة على التدقيق", "Audit overview"),
    "tax_reconciliation": ("مطابقة الضريبة", "Tax reconciliation"),
    "financial_statements": ("القوائم المالية", "Financial statements"),
    "executive_kpi": ("مؤشرات الإدارة", "Executive KPIs"),
    "engineering_spc": ("ضبط العملية", "Process control"),
    "data_science_eda": ("استكشاف البيانات", "Data-science EDA"),
}


def _dashboard(  # noqa: PLR0917 - the arguments are the parts of one dashboard
    profession: str,
    contract: DatasetContract,
    widgets: list[Widget],
    layout: list[LayoutItem],
    theme: Theme,
    filters: list[FilterControl],
) -> Dashboard:
    """Assemble the dashboard after checking the contract covers its columns."""
    missing = [column for column in CONTRACTS[profession] if column not in contract.columns]
    if missing:
        raise ValueError(f"dataset is missing columns {missing} for {profession!r}")
    titles = TITLES[profession]
    return Dashboard(
        dashboard_id=f"dashboard:{profession}",
        title_ar=titles[0],
        title_en=titles[1],
        widgets=widgets,
        layout=layout,
        filters=filters,
        parameters=[Parameter(name="period", default="2026", label_ar="الفترة", label_en="Period")],
        theme=theme,
        dataset_id=contract.dataset_id,
        dataset_hash=contract.dataset_hash,
    )


def _period() -> FieldRef:
    """The period column every template filters on."""
    return FieldRef(field="period", dtype="text")


def build(profession: str, contract: DatasetContract, *, theme: Theme | None = None) -> Dashboard:
    """Build one profession's dashboard against a dataset contract."""
    if profession not in CONTRACTS:
        raise KeyError(f"unknown profession {profession!r}; known: {', '.join(PROFESSIONS)}")
    theme = theme or Theme()
    rows_widget = Widget(
        widget_id="rows", kind=WidgetKind.TABLE, title_ar="الصفوف المصدرية", title_en="Source rows"
    )

    if profession == "audit_overview":
        widgets = [
            Widget(
                widget_id="by_type",
                kind=WidgetKind.CHART,
                title_ar="الملاحظات حسب النوع",
                title_en="Findings by type",
                spec=_spec(
                    contract,
                    chart_id="audit-by-type",
                    title_ar="الملاحظات حسب النوع",
                    title_en="Findings by type",
                    mark=MarkType.BAR,
                    encoding={
                        Channel.X: FieldRef(field="finding_type", dtype="text"),
                        Channel.Y: FieldRef(field="amount", dtype="money", aggregate=Aggregate.SUM),
                    },
                    x_title=("النوع", "Type"),
                    y_title=("المبلغ", "Amount"),
                    theme=theme,
                    aggregated=True,
                ),
                drill_through=_drill("rows", {"finding_type": "finding_type"}),
            ),
            Widget(
                widget_id="by_severity",
                kind=WidgetKind.CHART,
                title_ar="الملاحظات حسب الخطورة",
                title_en="Findings by severity",
                spec=_spec(
                    contract,
                    chart_id="audit-by-severity",
                    title_ar="الملاحظات حسب الخطورة",
                    title_en="Findings by severity",
                    mark=MarkType.COLUMN,
                    encoding={
                        Channel.X: FieldRef(field="severity", dtype="text"),
                        Channel.Y: FieldRef(field="amount", dtype="money", aggregate=Aggregate.SUM),
                    },
                    x_title=("الخطورة", "Severity"),
                    y_title=("المبلغ", "Amount"),
                    theme=theme,
                    aggregated=True,
                ),
            ),
            Widget(
                widget_id="total",
                kind=WidgetKind.KPI,
                title_ar="إجمالي المبالغ",
                title_en="Total amount",
                measure="sum(amount)",
            ),
            rows_widget,
        ]
        filters = [
            FilterControl(
                field="severity",
                label_ar="الخطورة",
                label_en="Severity",
                widget_ids=["by_type", "total"],
            )
        ]
        return _dashboard(
            profession,
            contract,
            widgets,
            _layout([[("by_type", 6), ("by_severity", 6)], [("total", 4), ("rows", 8)]]),
            theme,
            filters,
        )

    if profession == "tax_reconciliation":
        widgets = [
            Widget(
                widget_id="declared_vs_assessed",
                kind=WidgetKind.CHART,
                title_ar="المعلن مقابل المقدَّر",
                title_en="Declared vs assessed",
                spec=_spec(
                    contract,
                    chart_id="tax-declared-assessed",
                    title_ar="المعلن مقابل المقدَّر",
                    title_en="Declared vs assessed",
                    mark=MarkType.COLUMN,
                    encoding={
                        Channel.X: _period(),
                        Channel.Y: FieldRef(field="declared", dtype="money"),
                    },
                    x_title=("الفترة", "Period"),
                    y_title=("المبلغ", "Amount"),
                    theme=theme,
                ),
                drill_through=_drill("rows", {"period": "period"}),
            ),
            Widget(
                widget_id="difference",
                kind=WidgetKind.CHART,
                title_ar="الفرق عبر الفترات",
                title_en="Difference by period",
                spec=_spec(
                    contract,
                    chart_id="tax-difference",
                    title_ar="الفرق عبر الفترات",
                    title_en="Difference by period",
                    mark=MarkType.WATERFALL,
                    encoding={
                        Channel.X: _period(),
                        Channel.Y: FieldRef(field="difference", dtype="money"),
                    },
                    x_title=("الفترة", "Period"),
                    y_title=("الفرق", "Difference"),
                    theme=theme,
                ),
            ),
            Widget(
                widget_id="assessed_total",
                kind=WidgetKind.KPI,
                title_ar="إجمالي المقدَّر",
                title_en="Assessed total",
                measure="sum(assessed)",
            ),
            rows_widget,
        ]
        filters = [
            FilterControl(
                field="period",
                label_ar="الفترة",
                label_en="Period",
                widget_ids=["declared_vs_assessed", "difference"],
            )
        ]
        return _dashboard(
            profession,
            contract,
            widgets,
            _layout(
                [
                    [("declared_vs_assessed", 6), ("difference", 6)],
                    [("assessed_total", 4), ("rows", 8)],
                ]
            ),
            theme,
            filters,
        )

    if profession == "financial_statements":
        widgets = [
            Widget(
                widget_id="current",
                kind=WidgetKind.CHART,
                title_ar="بنود القائمة الحالية",
                title_en="Current statement lines",
                spec=_spec(
                    contract,
                    chart_id="fs-current",
                    title_ar="بنود القائمة الحالية",
                    title_en="Current statement lines",
                    mark=MarkType.BAR,
                    encoding={
                        Channel.X: FieldRef(field="line_item", dtype="text"),
                        Channel.Y: FieldRef(field="current", dtype="money"),
                    },
                    x_title=("البند", "Line"),
                    y_title=("القيمة", "Value"),
                    theme=theme,
                ),
                drill_through=_drill("rows", {"line_item": "line_item"}),
            ),
            Widget(
                widget_id="prior",
                kind=WidgetKind.CHART,
                title_ar="الفترة السابقة",
                title_en="Prior period",
                spec=_spec(
                    contract,
                    chart_id="fs-prior",
                    title_ar="الفترة السابقة",
                    title_en="Prior period",
                    mark=MarkType.COLUMN,
                    encoding={
                        Channel.X: FieldRef(field="line_item", dtype="text"),
                        Channel.Y: FieldRef(field="prior", dtype="money"),
                    },
                    x_title=("البند", "Line"),
                    y_title=("الفترة السابقة", "Prior"),
                    theme=theme,
                ),
            ),
            rows_widget,
        ]
        filters = [
            FilterControl(
                field="line_item",
                label_ar="البند",
                label_en="Line",
                widget_ids=["current", "prior"],
            )
        ]
        return _dashboard(
            profession,
            contract,
            widgets,
            _layout([[("current", 6), ("prior", 6)], [("rows", 12)]]),
            theme,
            filters,
        )

    if profession == "executive_kpi":
        widgets = [
            Widget(
                widget_id="revenue_trend",
                kind=WidgetKind.CHART,
                title_ar="الإيراد عبر الفترات",
                title_en="Revenue over periods",
                spec=_spec(
                    contract,
                    chart_id="kpi-revenue",
                    title_ar="الإيراد عبر الفترات",
                    title_en="Revenue over periods",
                    mark=MarkType.LINE,
                    encoding={
                        Channel.X: _period(),
                        Channel.Y: FieldRef(field="revenue", dtype="money"),
                    },
                    x_title=("الفترة", "Period"),
                    y_title=("الإيراد", "Revenue"),
                    theme=theme,
                ),
                drill_through=_drill("rows", {"period": "period"}),
            ),
            Widget(
                widget_id="target_gauge",
                kind=WidgetKind.CHART,
                title_ar="التحقيق مقابل الهدف",
                title_en="Achievement against target",
                spec=_spec(
                    contract,
                    chart_id="kpi-gauge",
                    title_ar="التحقيق مقابل الهدف",
                    title_en="Achievement against target",
                    mark=MarkType.GAUGE,
                    encoding={Channel.Y: FieldRef(field="revenue", dtype="money")},
                    x_title=("", ""),
                    y_title=("الإيراد", "Revenue"),
                    theme=theme,
                    scales=[Scale(channel=Channel.Y, type=ScaleType.LINEAR, domain=[0.0, 1.0])],
                ),
            ),
            Widget(
                widget_id="revenue_total",
                kind=WidgetKind.KPI,
                title_ar="إجمالي الإيراد",
                title_en="Total revenue",
                measure="sum(revenue)",
            ),
            rows_widget,
        ]
        filters = [
            FilterControl(
                field="period", label_ar="الفترة", label_en="Period", widget_ids=["revenue_trend"]
            )
        ]
        return _dashboard(
            profession,
            contract,
            widgets,
            _layout(
                [[("revenue_trend", 8), ("target_gauge", 4)], [("revenue_total", 4), ("rows", 8)]]
            ),
            theme,
            filters,
        )

    if profession == "engineering_spc":
        widgets = [
            Widget(
                widget_id="control",
                kind=WidgetKind.CHART,
                title_ar="لوحة ضبط القياس",
                title_en="Measurement control chart",
                spec=_spec(
                    contract,
                    chart_id="spc-control",
                    title_ar="لوحة ضبط القياس",
                    title_en="Measurement control chart",
                    mark=MarkType.CONTROL_CHART,
                    encoding={
                        Channel.X: FieldRef(field="sample", dtype="text"),
                        Channel.Y: FieldRef(field="measurement", dtype="number"),
                    },
                    x_title=("العينة", "Sample"),
                    y_title=("القياس", "Measurement"),
                    theme=theme,
                ),
                drill_through=_drill("rows", {"sample": "sample"}),
            ),
            Widget(
                widget_id="distribution",
                kind=WidgetKind.CHART,
                title_ar="توزيع القياسات",
                title_en="Measurement distribution",
                spec=_spec(
                    contract,
                    chart_id="spc-histogram",
                    title_ar="توزيع القياسات",
                    title_en="Measurement distribution",
                    mark=MarkType.HISTOGRAM,
                    encoding={Channel.X: FieldRef(field="measurement", dtype="number")},
                    x_title=("القياس", "Measurement"),
                    y_title=("التكرار", "Count"),
                    theme=theme,
                ),
            ),
            Widget(
                widget_id="mean",
                kind=WidgetKind.KPI,
                title_ar="المتوسط",
                title_en="Mean",
                measure="avg(measurement)",
            ),
            rows_widget,
        ]
        filters = [
            FilterControl(
                field="sample", label_ar="العينة", label_en="Sample", widget_ids=["control"]
            )
        ]
        return _dashboard(
            profession,
            contract,
            widgets,
            _layout([[("control", 12)], [("distribution", 6), ("mean", 3), ("rows", 3)]]),
            theme,
            filters,
        )

    widgets = [
        Widget(
            widget_id="distribution",
            kind=WidgetKind.CHART,
            title_ar="توزيع القيم",
            title_en="Value distribution",
            spec=_spec(
                contract,
                chart_id="eda-histogram",
                title_ar="توزيع القيم",
                title_en="Value distribution",
                mark=MarkType.HISTOGRAM,
                encoding={Channel.X: FieldRef(field="value", dtype="number")},
                x_title=("القيمة", "Value"),
                y_title=("التكرار", "Count"),
                theme=theme,
            ),
        ),
        Widget(
            widget_id="by_feature",
            kind=WidgetKind.CHART,
            title_ar="القيم حسب الخاصية",
            title_en="Values by feature",
            spec=_spec(
                contract,
                chart_id="eda-by-feature",
                title_ar="القيم حسب الخاصية",
                title_en="Values by feature",
                mark=MarkType.BOX,
                encoding={
                    Channel.X: FieldRef(field="feature", dtype="text"),
                    Channel.Y: FieldRef(field="value", dtype="number"),
                },
                x_title=("الخاصية", "Feature"),
                y_title=("القيمة", "Value"),
                theme=theme,
            ),
            drill_through=_drill("rows", {"feature": "feature"}),
        ),
        rows_widget,
    ]
    filters = [
        FilterControl(
            field="feature",
            label_ar="الخاصية",
            label_en="Feature",
            widget_ids=["distribution", "by_feature"],
        )
    ]
    return _dashboard(
        profession,
        contract,
        widgets,
        _layout([[("distribution", 6), ("by_feature", 6)], [("rows", 12)]]),
        theme,
        filters,
    )
