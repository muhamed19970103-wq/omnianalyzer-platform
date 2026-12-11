"""تصدير اللوحة كملف HTML واحد، من حالة الشاشة نفسها مش من حساب تاني.

الشاشة بتحسب أرقامها بنفسها (`totals()` و`series()`)، والمُصدِّر بياخد نفس
الأرقام دي ويبني منها موديل `Dashboard` اللي `viz.export.export_dashboard_html`
بيرسمه. يعني مفيش رقم بيتولد هنا: كل قيمة في الملف كانت على الشاشة قبل التصدير.

قاعدة تانية: القسم اللي مالوش بيانات بيتشال بالكامل — مش بيتطبع صفر. لو الشاشة
فاضية، مفيش ملف بيتكتب أصلاً، والشاشة بتقول السبب.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd

from omni import __version__
from omni.branding.catalog import t
from omni.core.ids import canonical_json, sha256_hex
from omni.format.numbers import number_text
from omni.viz.dashboard import Dashboard, LayoutItem, Widget, WidgetKind
from omni.viz.export import export_dashboard_html
from omni.viz.models import (
    Axis,
    Channel,
    ChartSpec,
    DataRef,
    FieldRef,
    Integrity,
    MarkType,
)

__all__ = ["build_document", "export_html", "slice_hash"]

#: أعمدة الشاشة اللي الملف بيوصّلها. الأسماء دي هي أسماء أعمدة الجدول المؤقت
#: اللي بيرسم منه الشارت، مش أعمدة المستخدم.
_LABEL: str = "label"
_VALUE: str = "value"


def slice_hash(screen: Any) -> str:
    """بصمة الشريحة اللي الشاشة بترسمها: المصدر والفلتر والبعد والمقياس.

    البصمة دي هي اللي بتربط أرقام الملف بالحاجة اللي أنتجتها، فأي اختلاف في
    الفلتر بيغيّرها.
    """
    model = getattr(screen, "_model", None)
    where, params = screen._where()
    return sha256_hex(
        canonical_json(
            {
                "source": "" if model is None else str(model.source),
                "where": where,
                "params": [str(item) for item in params],
                "dimension": str(getattr(screen, "_dimension", "")),
                "measure": str(getattr(screen, "_measure", "")),
                "aggregation": str(getattr(screen, "_aggregation", "")),
            }
        )
    )


def _chart(screen: Any, series: list[tuple[str, float]], dataset_hash: str) -> ChartSpec:
    """الشارت زي ما هو على الشاشة: نفس الأعمدة ونفس الترتيب."""
    dimension = str(getattr(screen, "_dimension", "") or t("shell.dashboard_export.dimension"))
    measure = str(getattr(screen, "_measure", "") or t("shell.dashboard_export.measure"))
    return ChartSpec(
        chart_id="dashboard-bars",
        title_ar=t("shell.dashboard_export.chart_title", measure=measure, dimension=dimension),
        title_en=f"{measure} by {dimension}",
        mark=MarkType.COLUMN,
        data=DataRef(
            dataset_id=str(getattr(getattr(screen, "_model", None), "source", "table")),
            dataset_hash=dataset_hash,
            row_count=len(series),
            columns=[_LABEL, _VALUE],
        ),
        encoding={
            Channel.X: FieldRef(field=_LABEL, dtype="text"),
            # بدون `aggregate`: الشاشة بترسم سلسلة متجمّعة جاهزة (صف لكل فئة)،
            # والرسم بيعرضها زي ما هي. الحطّ هنا كان بيطبع «sum(value)» إنجليزي
            # في صفحة عربية بالكامل، وكمان بيدّعي تجميع تاني مش بيحصل.
            Channel.Y: FieldRef(field=_VALUE, dtype="money"),
        },
        axes=[
            Axis(channel=Channel.X, title_ar=dimension, title_en=dimension),
            # المحور بيعلن صيغته: الرقم المالي بفاصلة آلاف وخانتين، زي كروت
            # الإجمالي فوقه بالظبط. الصيغة بتتنفّذ في المحرك مش في الشاشة.
            Axis(channel=Channel.Y, title_ar=measure, title_en=measure, label_format="#,##0.00"),
        ],
        integrity=Integrity(
            aggregated=False,
            plotted_row_count=len(series),
            source_row_count=int(screen.totals().get("rows", 0)),
        ),
        created_at=datetime.now(UTC),
        provenance_node_id=dataset_hash,
    )


def _stamp(screen: Any, dataset_hash: str) -> str:
    """سطر المصدر: المشروع والتاريخ والنسخة، والبصمة اللي الملف اتولد منها."""
    window = screen.window()
    project = str(getattr(window, "_dataset_label", "") or t("shell.controller.dataset_fallback"))
    stamp = datetime.now().astimezone().strftime("%Y-%m-%d %H:%M")
    return t(
        "shell.dashboard_export.stamp",
        project=project,
        when=stamp,
        version=__version__,
        sha=dataset_hash[:12],
    )


def build_document(
    screen: Any, frame: pd.DataFrame | None = None
) -> tuple[Dashboard, dict[str, Any], pd.DataFrame | None]:
    """حوّل حالة الشاشة لموديل `Dashboard` + الإطارات اللي بيرسمها المُصدِّر.

    بترجع الموديل، والقاموس اللي فيه قيم الكروت وأعمدة الشارت، وجدول الصفوف
    (أو `None` لو مفيش صفوف). لو الشاشة مالهاش أرقام، الموديل بيرجع بأقل من
    عنصر واحد وده مش مسموح في `Dashboard` — فبترمي `ValueError` وبتقول السبب.
    """
    totals = screen.totals()
    series = list(screen.series())
    if not totals or not series:
        raise ValueError(t("shell.dashboard_export.nothing_to_export"))
    dataset_hash = slice_hash(screen)
    widgets: list[Widget] = []
    layout: list[LayoutItem] = []
    frames: dict[str, Any] = {}

    cards = (
        (
            "kpi-total",
            "shell.dashboard.grand_total",
            "total",
            number_text(totals["total"], "money"),
        ),
        ("kpi-rows", "shell.dashboard.row_count", "rows", f"{int(totals['rows']):,}"),
        (
            "kpi-average",
            "shell.dashboard.avg",
            "average",
            number_text(totals["average"], "money"),
        ),
    )
    for index, (widget_id, title_key, measure, shown) in enumerate(cards):
        widgets.append(
            Widget(
                widget_id=widget_id,
                kind=WidgetKind.KPI,
                title_ar=t(title_key),
                title_en=t(title_key),
                measure=measure,
            )
        )
        layout.append(LayoutItem(widget_id=widget_id, column=index * 4, row=0, width=4, height=3))
        frames[widget_id] = shown

    # عنوان القسم «حسب المنطقة»، والشارت جوّاه بيقول «المبلغ حسب المنطقة»:
    # تكرار العنوان كان بيبان كأنه سطر مكرر بالغلط.
    chart_title = t(
        "shell.dashboard_export.chart_heading",
        dimension=str(getattr(screen, "_dimension", "")),
    )
    widgets.append(
        Widget(
            widget_id="chart-bars",
            kind=WidgetKind.CHART,
            title_ar=chart_title,
            title_en=chart_title,
            spec=_chart(screen, series, dataset_hash),
        )
    )
    layout.append(LayoutItem(widget_id="chart-bars", column=0, row=3, width=12, height=15))
    frames["chart-bars"] = pd.DataFrame(series, columns=[_LABEL, _VALUE])

    row = 18
    if frame is not None and not frame.empty:
        widgets.append(
            Widget(
                widget_id="table-rows",
                kind=WidgetKind.TABLE,
                title_ar=t("shell.dashboard_export.table_title"),
                title_en=t("shell.dashboard_export.table_title"),
            )
        )
        layout.append(LayoutItem(widget_id="table-rows", column=0, row=row, width=12, height=10))
        row += 10

    widgets.append(
        Widget(
            widget_id="stamp",
            kind=WidgetKind.TEXT,
            title_ar=t("shell.dashboard_export.stamp_title"),
            title_en=t("shell.dashboard_export.stamp_title"),
            text_ar=_stamp(screen, dataset_hash),
            text_en=_stamp(screen, dataset_hash),
        )
    )
    layout.append(LayoutItem(widget_id="stamp", column=0, row=row, width=12, height=3))

    dashboard = Dashboard(
        dashboard_id="dashboard-export",
        title_ar=t(
            "shell.dashboard_export.title",
            project=str(
                getattr(screen.window(), "_dataset_label", "")
                or t("shell.controller.dataset_fallback")
            ),
        ),
        title_en="Dashboard",
        widgets=widgets,
        layout=layout,
        dataset_id=str(getattr(getattr(screen, "_model", None), "source", "table")),
        dataset_hash=dataset_hash,
    )
    return dashboard, frames, frame


def export_html(screen: Any, path: str | Path, *, limit: int = 100) -> Path:
    """اكتب اللوحة كملف HTML واحد، وارجّع مكانه.

    البوابة التجارية (القرار المؤقت، ومحتاج قرار تجاري موحّد قبل أي نسخة بيعية):
    كل دوال `viz.export` بتبدأ بـ`require("chart")`، وتصدير الشاشة الحالي
    (PNG/SVG في `ui/shell/dashboard.py`) **مش** بيمر عليها. السلوكنين لازم
    يتفقوا: يا الاتنين متبوّبين يا الاتنين مفتوحين.

    النهاردة الاتنين مفتوحين عمليًا، لأن النسخة اللي بتتبني للمكتب مش نسخة
    تجارية (`core.licence.commercial_build()` بترجع False)، و`refusal()` بترجع
    None على طول في البناء ده — فالبوابة مش بتتسأل أصلاً. أول ما يتعمل بناء
    بـ`OMNI_COMMERCIAL=1`، الزرار ده هيبقى متبوّب وPNG/SVG لأ، وده اللي لازم
    يتصلّح قبل البيع. الاختبار
    `test_the_export_is_not_gated_in_the_office_build` بيثبت سلوك النهاردة.
    """
    frame = _frame(screen, limit=limit)
    dashboard, frames, table = build_document(screen, frame)
    return export_dashboard_html(dashboard, frames, path, source_rows=table)


def _frame(screen: Any, *, limit: int) -> pd.DataFrame | None:
    """أول صفوف من نفس اللي الشاشة بترسم منه، أو `None` لو مفيش صفوف.

    الحد ده عرض مش حساب: الجدول في الملف صفحة أولى، والبصمة فوق بتقول من أي
    شريحة اتولد.
    """
    model = getattr(screen, "_model", None)
    if model is None:
        return None
    where, params = screen._where()
    # اسم المصدر جاي من الموديل (مش من المستخدم)، والفلتر بارامترات مربوطة.
    sql = f"SELECT * FROM {model.source}{where} LIMIT {int(limit)}"  # noqa: S608
    try:
        rows = model.query(sql, params)
    except Exception:
        return None
    columns = list(getattr(model, "columns", []) or [])
    if not rows or not columns:
        return None
    frame = pd.DataFrame(rows, columns=columns[: len(rows[0])])
    # نفس شكل الأرقام اللي على الشاشة: فاصلة آلاف ورقمين عشريين. القيمة زي ما
    # هي، اللي بيتغيّر شكلها بس.
    for name in frame.columns:
        if pd.api.types.is_float_dtype(frame[name]):
            frame[name] = frame[name].map(lambda value: number_text(value, "money"))
        elif pd.api.types.is_integer_dtype(frame[name]):
            frame[name] = frame[name].map(lambda value: number_text(value, "count"))
    return frame
