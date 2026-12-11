"""Export a chart or a dashboard as PNG, SVG, PDF, HTML or PPTX.

The formats split into two jobs. A chart becomes a picture through matplotlib, so
PNG, SVG and PDF come from the same draw and cannot disagree. A dashboard becomes
a page: HTML keeps the charts as inline vector graphics with real tables and real
focusable controls, and PPTX places the same pictures on slides with their source
line in the notes.
"""

from __future__ import annotations

import html as html_module
import tempfile
from collections.abc import Mapping
from decimal import Decimal
from pathlib import Path
from typing import Any

from pptx import Presentation
from pptx.util import Inches

from omni.viz import render as render_module
from omni.viz.dashboard import Dashboard, WidgetKind
from omni.viz.models import ChartSpec
from omni.viz.palettes import categorical
from omni.viz.render import render
from omni.viz.shaping import format_number

__all__ = [
    "CHART_FORMATS",
    "export_chart",
    "export_dashboard_html",
    "export_dashboard_pptx",
    "export_dashboard_svg",
]

#: Formats matplotlib writes from the same draw.
CHART_FORMATS: tuple[str, ...] = ("png", "svg", "pdf")


def export_chart(
    spec: ChartSpec,
    rows: Any,
    path: str | Path,
    *,
    fmt: str | None = None,
    size: tuple[float, float] = (
        render_module.CHART_WIDTH_INCHES,
        render_module.CHART_HEIGHT_INCHES,
    ),
    dpi: int = render_module.CHART_DPI,
) -> Path:
    """Write one chart in any of the three picture formats."""
    from omni.commercial.guards import require  # noqa: PLC0415 - see guards

    require("chart")
    suffix = (fmt or Path(path).suffix.lstrip(".") or "png").lower()
    if suffix not in CHART_FORMATS:
        raise ValueError(f"format {suffix!r} is not one of {', '.join(CHART_FORMATS)}")
    result = render(spec, rows, path, fmt=suffix, size=size, dpi=dpi)
    return result.path


def _svg_text(spec: ChartSpec, rows: Any, *, size: tuple[float, float] = (6.0, 4.0)) -> str:
    """The chart as inline SVG, for a page that must stay one file."""
    with tempfile.TemporaryDirectory() as directory:
        target = Path(directory) / f"{spec.chart_id}.svg"
        render(spec, rows, target, fmt="svg", size=size, dpi=96)
        return target.read_text(encoding="utf-8")


def export_dashboard_svg(
    dashboard: Dashboard,
    widget_frames: Mapping[str, Any],
    out_dir: str | Path,
) -> dict[str, Path]:
    """Write every chart widget as its own SVG file."""
    from omni.commercial.guards import require  # noqa: PLC0415 - see guards

    require("chart")
    directory = Path(out_dir)
    directory.mkdir(parents=True, exist_ok=True)
    written: dict[str, Path] = {}
    for widget in dashboard.widgets:
        if widget.kind is not WidgetKind.CHART or widget.spec is None:
            continue
        rows = widget_frames.get(widget.widget_id)
        if rows is None:
            continue
        target = directory / f"{widget.widget_id}.svg"
        target.write_text(_svg_text(widget.spec, rows), encoding="utf-8")
        written[widget.widget_id] = target
    return written


def _page_css(dashboard: Dashboard) -> str:
    """Colours from the declared palette, with focus made visible."""
    theme = dashboard.theme
    background = "#101418" if theme.dark_mode else "#FFFFFF"
    foreground = "#E8EAED" if theme.dark_mode else "#1A1A1A"
    accent = categorical(theme.palette_id, 1)[0]
    return f"""
    :root {{ color-scheme: {"dark" if theme.dark_mode else "light"}; }}
    body {{ margin: 0; padding: 1.2rem; background: {background}; color: {foreground};
            font-family: "Segoe UI", "Noto Naskh Arabic", sans-serif; }}
    h1 {{ font-size: 1.3rem; margin: 0 0 1rem; }}
    .grid {{ display: grid; grid-template-columns: repeat(12, 1fr); gap: 0.8rem; }}
    .widget {{ border: 1px solid {foreground}33; border-radius: 8px; padding: 0.6rem;
               display: flex; flex-direction: column; gap: 0.4rem; }}
    .widget h2 {{ font-size: 0.95rem; margin: 0; }}
    .kpi {{ font-size: 1.9rem; font-variant-numeric: tabular-nums; direction: ltr; }}
    .filters {{ display: flex; gap: 0.8rem; flex-wrap: wrap; margin-bottom: 1rem; }}
    .filters label {{ display: flex; flex-direction: column; font-size: 0.8rem;
                      gap: 0.2rem; }}
    select, input {{ font: inherit; padding: 0.3rem;
                     border: 1px solid {foreground}66; border-radius: 6px; }}
    a, button, select, input {{ outline-offset: 2px; }}
    :focus-visible {{ outline: 3px solid {accent}; }}
    .skip {{ position: absolute; inset-inline-start: -999px; }}
    .skip:focus {{ inset-inline-start: 0.5rem; top: 0.5rem;
                   background: {background}; padding: 0.4rem; }}
    table {{ border-collapse: collapse; width: 100%; font-size: 0.8rem; }}
    caption {{ text-align: start; font-weight: 600; padding-bottom: 0.3rem; }}
    th, td {{ border: 1px solid {foreground}33; padding: 0.25rem 0.4rem; text-align: start; }}
    svg {{ width: 100%; max-width: 100%; height: auto; display: block;
           margin-inline: auto; }}
    """


def export_dashboard_html(
    dashboard: Dashboard,
    widget_frames: Mapping[str, Any],
    path: str | Path,
    *,
    source_rows: Any | None = None,
) -> Path:
    """Write the dashboard as one self-contained, right-to-left page.

    Charts are inline SVG, numbers are real text, filters are real form controls
    with labels, and the source rows are a real table: a reader can tab through
    the page and a screen reader can read it.
    """
    from omni.commercial.guards import require  # noqa: PLC0415 - see guards

    require("chart")
    direction = "rtl" if dashboard.theme.direction == "rtl" else "ltr"
    title = dashboard.title_ar if direction == "rtl" else dashboard.title_en
    parts: list[str] = [
        "<!doctype html>",
        f'<html lang="{"ar" if direction == "rtl" else "en"}" dir="{direction}">',
        "<head>",
        '<meta charset="utf-8">',
        f"<title>{html_module.escape(title)}</title>",
        f"<style>{_page_css(dashboard)}</style>",
        "</head>",
        "<body>",
        '<a class="skip" href="#content">تخطَّ إلى المحتوى</a>',
    ]
    parts.append(f"<h1>{html_module.escape(title)}</h1>")
    if dashboard.filters:
        parts.append('<form class="filters" aria-label="المرشحات">')
        for index, control in enumerate(dashboard.filters):
            label = control.label_ar if direction == "rtl" else control.label_en
            control_id = f"filter-{index}-{control.field}"
            parts.append(f'<label for="{control_id}">{html_module.escape(label)}')
            if control.kind == "select":
                parts.append(
                    f'<select id="{control_id}" name="{html_module.escape(control.field)}">'
                )
                parts.append('<option value="">الكل</option>')
                parts.append("</select>")
            else:
                field = html_module.escape(control.field)
                parts.append(f'<input id="{control_id}" name="{field}" type="text">')
            parts.append("</label>")
        parts.append("</form>")
    parts.append('<main id="content" class="grid">')
    for widget in dashboard.widgets:
        title_text = widget.title_ar if direction == "rtl" else widget.title_en
        parts.append(
            f'<section class="widget" id="{html_module.escape(widget.widget_id)}" '
            f'style="grid-column: span {max(3, _span(dashboard, widget.widget_id))}">'
        )
        # الجدول بياخد عنوانه من `<caption>` جوّاه، فـ`<h2>` تاني كان بيطلع
        # السطر مرتين فوق بعض في الملف المصدَّر.
        if widget.kind is not WidgetKind.TABLE:
            parts.append(f"<h2>{html_module.escape(title_text)}</h2>")
        if widget.kind is WidgetKind.CHART and widget.spec is not None:
            rows = widget_frames.get(widget.widget_id)
            if rows is not None:
                parts.append(_svg_text(widget.spec, rows))
        elif widget.kind is WidgetKind.KPI:
            value = widget_frames.get(widget.widget_id, "")
            parts.append(f'<p class="kpi" dir="ltr">{html_module.escape(_kpi_text(value))}</p>')
        elif widget.kind is WidgetKind.TEXT:
            text = widget.text_ar if direction == "rtl" else widget.text_en
            parts.append(f"<p>{html_module.escape(text or '')}</p>")
        elif widget.kind is WidgetKind.TABLE and source_rows is not None:
            parts.append(_table_html(source_rows, caption=title_text))
        if widget.drill_through is not None:
            target_id = html_module.escape(widget.drill_through.target_widget_id)
            drill_label = (
                widget.drill_through.label_ar
                if direction == "rtl"
                else widget.drill_through.label_en
            )
            parts.append(f'<a href="#{target_id}">{html_module.escape(drill_label)}</a>')
        parts.append("</section>")
    parts.append("</main>")
    parts.append("</body></html>")
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("\n".join(parts), encoding="utf-8")
    return target


def _kpi_text(value: Any) -> str:
    """A KPI as a number a reader can take in, not the raw float.

    The dashboard total is summed as a float, so 14,000.00 of amounts arrives as
    13999.999999963004 and the page printed all of it. The value stays exact
    upstream; the page shows the number the reader is owed.
    """
    if isinstance(value, bool) or not isinstance(value, (int, float, Decimal)):
        return str(value)
    return format_number(value, places=0 if isinstance(value, int) else 2)


def _span(dashboard: Dashboard, widget_id: str) -> int:
    """How many grid columns a widget occupies."""
    for item in dashboard.layout:
        if item.widget_id == widget_id:
            return item.width
    return 12


def _table_html(rows: Any, *, caption: str) -> str:
    """A real table: caption, header scope, and no layout-by-div."""
    frame = rows
    columns = list(frame.columns)
    parts = [f"<table><caption>{html_module.escape(caption)}</caption><thead><tr>"]
    for column in columns:
        parts.append(f'<th scope="col">{html_module.escape(str(column))}</th>')
    parts.append("</tr></thead><tbody>")
    for record in frame.itertuples(index=False):
        parts.append("<tr>")
        for value in record:
            parts.append(f"<td>{html_module.escape(str(value))}</td>")
        parts.append("</tr>")
    parts.append("</tbody></table>")
    return "".join(parts)


def export_dashboard_pptx(
    dashboard: Dashboard,
    images: Mapping[str, Path],
    path: str | Path,
) -> Path:
    """Write the dashboard as slides: one picture per chart, source in the notes."""
    from omni.commercial.guards import require  # noqa: PLC0415 - see guards

    require("chart")
    presentation = Presentation()
    cover = presentation.slides.add_slide(presentation.slide_layouts[5])
    cover.shapes.title.text = dashboard.title_ar
    for widget in dashboard.widgets:
        image = images.get(widget.widget_id)
        if image is None:
            continue
        slide = presentation.slides.add_slide(presentation.slide_layouts[5])
        slide.shapes.title.text = widget.title_ar
        slide.shapes.add_picture(str(image), Inches(0.6), Inches(1.4), width=Inches(8.8))
        notes = slide.notes_slide.notes_text_frame
        if widget.spec is not None:
            notes.text = (
                f"chart_id={widget.spec.chart_id} dataset={widget.spec.data.dataset_id} "
                f"rows={widget.spec.data.row_count} provenance={widget.spec.provenance_node_id}"
            )
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    presentation.save(str(target))
    return target
