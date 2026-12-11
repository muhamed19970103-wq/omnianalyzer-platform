"""viz's entry point: every drawing capability the package offers, named in one place.

The chart layer is reached today through a dozen module paths, from the shell,
the API, the CLI, the report writer and the notebook views. This module is the
one door: a caller reads :func:`capabilities` to know what the layer can draw,
and calls the entry it names.

``capabilities()``
    the capabilities as data: name, summary, the module that owns it and the
    callable itself.
``register(registry=None)``
    the execution table: ``name -> callable``. With no argument it returns a
    fresh table; with a mapping it fills that mapping and returns the same
    entries, so a host that keeps its own registry passes it in and needs no
    shared file to know what this package can do.

Nothing here re-implements a chart, changes a rule or wraps a function in a
second API: each capability is the package's own function or engine class,
reached by name. What a reader might expect and will not find is listed in
:data:`NOT_CAPABILITIES` with the reason it is not an entry.

Importing this module imports the package's engines (DuckDB for aggregation,
matplotlib for drawing). A caller that only needs the specification models
imports ``omni.viz.models`` directly, as it does today.
"""

from __future__ import annotations

from collections.abc import Callable, MutableMapping
from dataclasses import dataclass
from typing import Any, Final

from omni.viz import (
    aggregate,
    axis,
    cache,
    categories,
    crossfilter,
    dashboard,
    design_style,
    engine_bridge,
    export,
    lint,
    marks_extra,
    palettes,
    plugin_charts,
    shaping,
    templates,
)
from omni.viz import render as rendering

__all__ = [
    "CAPABILITIES",
    "ENTRY_VERSION",
    "NOT_CAPABILITIES",
    "Capability",
    "capabilities",
    "register",
    "resolve",
]

#: Bumped when the shape of this entry changes, not when a capability is added.
ENTRY_VERSION: Final = 1


@dataclass(frozen=True)
class Capability:
    """One thing the package can do, named the way a caller asks for it."""

    name: str
    summary: str
    call: Callable[..., Any]
    module: str

    def as_dict(self) -> dict[str, str]:
        """The capability as plain data, for a menu, a log or a test."""
        return {"name": self.name, "summary": self.summary, "module": self.module}


#: Every public function and engine class the package exposes, one entry each.
#: The names are ``<package>.<module>.<function>`` so a table collected from
#: several packages cannot collide.
CAPABILITIES: Final[tuple[Capability, ...]] = (
    # -- aggregation: the path from a table too large to draw to a grid
    Capability(
        name="viz.aggregate.identifier",
        summary="Accept a plain column name and refuse anything else.",
        call=aggregate.identifier,
        module="omni.viz.aggregate",
    ),
    Capability(
        name="viz.aggregate.scalar",
        summary="Run a one-row query and return its first column.",
        call=aggregate.scalar,
        module="omni.viz.aggregate",
    ),
    Capability(
        name="viz.aggregate.register_parquet",
        summary="Expose a parquet file as a view under a fixed name.",
        call=aggregate.register_parquet,
        module="omni.viz.aggregate",
    ),
    Capability(
        name="viz.aggregate.count_rows",
        summary="Row count of the registered source, optionally over a filtered slice.",
        call=aggregate.count_rows,
        module="omni.viz.aggregate",
    ),
    Capability(
        name="viz.aggregate.bin2d",
        summary="Bin two numeric columns and aggregate inside each cell.",
        call=aggregate.bin2d,
        module="omni.viz.aggregate",
    ),
    Capability(
        name="viz.aggregate.lttb",
        summary="Largest-Triangle-Three-Buckets: keep the points that carry the shape.",
        call=aggregate.lttb,
        module="omni.viz.aggregate",
    ),
    Capability(
        name="viz.aggregate.downsample_series",
        summary="Reduce a long series to a target and declare the reduction.",
        call=aggregate.downsample_series,
        module="omni.viz.aggregate",
    ),
    # -- the value axis every chart labels
    Capability(
        name="viz.axis.axis_ticks",
        summary="The tick values a value axis carries: round steps, a top chosen from the step.",
        call=axis.axis_ticks,
        module="omni.viz.axis",
    ),
    Capability(
        name="viz.axis.round_step",
        summary="The smallest round step at or above a raw step: 1/1.5/2/2.5/5 of a power of ten.",
        call=axis.round_step,
        module="omni.viz.axis",
    ),
    # -- the stateful engines a screen holds on to
    Capability(
        name="viz.cache.AggregateCache",
        summary="A directory of aggregate results keyed by what produced them.",
        call=cache.AggregateCache,
        module="omni.viz.cache",
    ),
    Capability(
        name="viz.cache.CachedDashboard",
        summary="A dashboard that answers a repeated view without rescanning.",
        call=cache.CachedDashboard,
        module="omni.viz.cache",
    ),
    Capability(
        name="viz.crossfilter.CrossFilterEngine",
        summary="One engine that answers every widget from one filtered slice.",
        call=crossfilter.CrossFilterEngine,
        module="omni.viz.crossfilter",
    ),
    Capability(
        name="viz.dashboard.Dashboard",
        summary="A dashboard: its widgets, filters and layout, hashed for provenance.",
        call=dashboard.Dashboard,
        module="omni.viz.dashboard",
    ),
    # -- categories
    Capability(
        name="viz.categories.other_label",
        summary="The name of the folded row, with how many categories it stands for.",
        call=categories.other_label,
        module="omni.viz.categories",
    ),
    Capability(
        name="viz.categories.cap_categories",
        summary="Keep the largest categories and fold the rest into one row.",
        call=categories.cap_categories,
        module="omni.viz.categories",
    ),
    # -- styling from the design tokens
    Capability(
        name="viz.design_style.chart_palette",
        summary="The series colours for one mode, taken from the tokens in a fixed order.",
        call=design_style.chart_palette,
        module="omni.viz.design_style",
    ),
    Capability(
        name="viz.design_style.register",
        summary="Publish both token modes as palettes the renderer can name.",
        call=design_style.register,
        module="omni.viz.design_style",
    ),
    Capability(
        name="viz.design_style.thousands",
        summary="A grouped plain number for an axis tick: no offset, no scientific notation.",
        call=design_style.thousands,
        module="omni.viz.design_style",
    ),
    Capability(
        name="viz.design_style.for_mode",
        summary="The chart style for one mode, taken from the tokens.",
        call=design_style.for_mode,
        module="omni.viz.design_style",
    ),
    # -- the number the chart plots
    Capability(
        name="viz.engine_bridge.measured_number",
        summary="The exact decimal a chart will plot, refusing a silent float.",
        call=engine_bridge.measured_number,
        module="omni.viz.engine_bridge",
    ),
    # -- export
    Capability(
        name="viz.export.export_chart",
        summary="Write one chart in any of the three picture formats.",
        call=export.export_chart,
        module="omni.viz.export",
    ),
    Capability(
        name="viz.export.export_dashboard_svg",
        summary="Write every chart widget as its own SVG file.",
        call=export.export_dashboard_svg,
        module="omni.viz.export",
    ),
    Capability(
        name="viz.export.export_dashboard_html",
        summary="Write the dashboard as one self-contained, right-to-left page.",
        call=export.export_dashboard_html,
        module="omni.viz.export",
    ),
    Capability(
        name="viz.export.export_dashboard_pptx",
        summary="Write the dashboard as slides: one picture per chart, source in the notes.",
        call=export.export_dashboard_pptx,
        module="omni.viz.export",
    ),
    # -- lint
    Capability(
        name="viz.lint.lint",
        summary="Every finding for one chart: the rules that stop a misleading picture.",
        call=lint.lint,
        module="omni.viz.lint",
    ),
    Capability(
        name="viz.lint.assert_clean",
        summary="Raise on any error-level finding, and return the warnings.",
        call=lint.assert_clean,
        module="omni.viz.lint",
    ),
    Capability(
        name="viz.lint.lint_comparison",
        summary="Findings for two charts a reader is expected to compare.",
        call=lint.lint_comparison,
        module="omni.viz.lint",
    ),
    # -- palettes and the contrast they are measured at
    Capability(
        name="viz.palettes.relative_luminance",
        summary="WCAG relative luminance of a colour.",
        call=palettes.relative_luminance,
        module="omni.viz.palettes",
    ),
    Capability(
        name="viz.palettes.contrast_ratio",
        summary="WCAG contrast ratio between two colours, from 1:1 to 21:1.",
        call=palettes.contrast_ratio,
        module="omni.viz.palettes",
    ),
    Capability(
        name="viz.palettes.categorical",
        summary="Distinct colours from a categorical palette, cycling when short.",
        call=palettes.categorical,
        module="omni.viz.palettes",
    ),
    Capability(
        name="viz.palettes.sequential",
        summary="A colour along a sequential ramp.",
        call=palettes.sequential,
        module="omni.viz.palettes",
    ),
    Capability(
        name="viz.palettes.check_contrast",
        summary="Colours in a palette that fall below the graphical contrast floor.",
        call=palettes.check_contrast,
        module="omni.viz.palettes",
    ),
    # -- chart-type plugins
    Capability(
        name="viz.plugin_charts.chart_type_plugins",
        summary="The chart-type plugins this build has loaded, by id.",
        call=plugin_charts.chart_type_plugins,
        module="omni.viz.plugin_charts",
    ),
    Capability(
        name="viz.plugin_charts.resolve_chart_type",
        summary="One plugin chart type as (name, mark, defaults), refusing what cannot be drawn.",
        call=plugin_charts.resolve_chart_type,
        module="omni.viz.plugin_charts",
    ),
    Capability(
        name="viz.plugin_charts.plugin_chart_types",
        summary="Every loaded chart type by the name it publishes.",
        call=plugin_charts.plugin_chart_types,
        module="omni.viz.plugin_charts",
    ),
    # -- drawing
    Capability(
        name="viz.render.render",
        summary="Draw one chart and write it to a path.",
        call=rendering.render,
        module="omni.viz.render",
    ),
    # -- text in a right-to-left chart
    Capability(
        name="viz.shaping.has_arabic",
        summary="True when the text contains at least one Arabic letter.",
        call=shaping.has_arabic,
        module="omni.viz.shaping",
    ),
    Capability(
        name="viz.shaping.shape",
        summary="Hand the canvas the text as written, refusing pre-shaped input.",
        call=shaping.shape,
        module="omni.viz.shaping",
    ),
    Capability(
        name="viz.shaping.format_number",
        summary="A Latin-digit number for a chart label, with a plain minus sign.",
        call=shaping.format_number,
        module="omni.viz.shaping",
    ),
    Capability(
        name="viz.shaping.aggregate_label",
        summary="The aggregation a reader sees: the aggregate word with the column's own name.",
        call=shaping.aggregate_label,
        module="omni.viz.shaping",
    ),
    Capability(
        name="viz.shaping.integrity_label",
        summary="The sentence a chart must carry when it aggregated or dropped points.",
        call=shaping.integrity_label,
        module="omni.viz.shaping",
    ),
    # -- profession templates
    Capability(
        name="viz.templates.required_columns",
        summary="The columns a profession's template reads.",
        call=templates.required_columns,
        module="omni.viz.templates",
    ),
    Capability(
        name="viz.templates.build",
        summary="Build one profession's dashboard against a dataset contract.",
        call=templates.build,
        module="omni.viz.templates",
    ),
    # -- the marks this branch added: the map, the calendar, the network
    Capability(
        name="viz.marks_extra.draw_map",
        summary="Draw a value per place on a map frame.",
        call=marks_extra.draw_map,
        module="omni.viz.marks_extra",
    ),
    Capability(
        name="viz.marks_extra.draw_treemap",
        summary="Draw a part-to-whole treemap.",
        call=marks_extra.draw_treemap,
        module="omni.viz.marks_extra",
    ),
    Capability(
        name="viz.marks_extra.draw_sunburst",
        summary="Draw a two-level sunburst.",
        call=marks_extra.draw_sunburst,
        module="omni.viz.marks_extra",
    ),
    Capability(
        name="viz.marks_extra.draw_sankey",
        summary="Draw flows from one column to another with their weights.",
        call=marks_extra.draw_sankey,
        module="omni.viz.marks_extra",
    ),
    Capability(
        name="viz.marks_extra.draw_radar",
        summary="Draw several measures around one centre.",
        call=marks_extra.draw_radar,
        module="omni.viz.marks_extra",
    ),
    Capability(
        name="viz.marks_extra.draw_bullet",
        summary="Draw a measure against its target and bands.",
        call=marks_extra.draw_bullet,
        module="omni.viz.marks_extra",
    ),
    Capability(
        name="viz.marks_extra.draw_network",
        summary="Draw a network of nodes and weighted edges.",
        call=marks_extra.draw_network,
        module="omni.viz.marks_extra",
    ),
    Capability(
        name="viz.marks_extra.draw_calendar_heatmap",
        summary="Draw a value per day over a calendar.",
        call=marks_extra.draw_calendar_heatmap,
        module="omni.viz.marks_extra",
    ),
    Capability(
        name="viz.marks_extra.calendar_cells",
        summary="The day cells a calendar heatmap fills, as data.",
        call=marks_extra.calendar_cells,
        module="omni.viz.marks_extra",
    ),
    Capability(
        name="viz.marks_extra.network_layout",
        summary="Place a network's nodes before anything is drawn.",
        call=marks_extra.network_layout,
        module="omni.viz.marks_extra",
    ),
    Capability(
        name="viz.marks_extra.draw_small_multiples",
        summary="Draw a grid of facet panels on a shared value scale.",
        call=marks_extra.draw_small_multiples,
        module="omni.viz.marks_extra",
    ),
    # -- the Arabic shaping this branch added on top of the digits
    Capability(
        name="viz.shaping.arabic_month",
        summary="The Arabic month name for a month the reader sees.",
        call=shaping.arabic_month,
        module="omni.viz.shaping",
    ),
)

#: What a reader might expect to find here, and why it is not a capability.
#: Value types are the vocabulary a caller receives, not an operation it calls;
#: the exceptions are raised, not invoked; the enums are choices a caller passes.
NOT_CAPABILITIES: Final[dict[str, str]] = {
    "viz.aggregate.AggregationResult": "a returned value: the binned frame and its confession",
    "viz.cache.CacheStats": "a counter a caller reads, not an operation",
    "viz.categories.CategoryCap": "a returned value: what the cap did",
    "viz.crossfilter.DashboardFrames": "a returned value: the frames one slice produced",
    "viz.crossfilter.FilterTiming": "a returned value: how long the slice took",
    "viz.dashboard.Widget": "a value inside a dashboard",
    "viz.dashboard.WidgetKind": "an enum a caller passes",
    "viz.dashboard.LayoutItem": "a value inside a dashboard",
    "viz.dashboard.FilterControl": "a value inside a dashboard",
    "viz.dashboard.Parameter": "a value inside a dashboard",
    "viz.dashboard.DrillThrough": "a value inside a dashboard",
    "viz.dashboard.Bookmark": "a value inside a dashboard",
    "viz.dashboard.Selection": "a value a caller passes to the cross-filter engine",
    "viz.dashboard.DashboardState": "a returned value: a saved view",
    "viz.design_style.ChartStyle": "a returned value: how one chart is painted",
    "viz.design_style.StyleError": "an exception type",
    "viz.lint.Severity": "an enum carried by a finding",
    "viz.lint.LintIssue": "a returned value: one finding",
    "viz.lint.ChartLintError": "an exception type raised by assert_clean",
    "viz.models.MarkType": "an enum a caller passes in a spec",
    "viz.models.Channel": "an enum a caller passes in a spec",
    "viz.models.ScaleType": "an enum a caller passes in a spec",
    "viz.models.Aggregate": "an enum a caller passes in a spec",
    "viz.models.TransformType": "an enum a caller passes in a spec",
    "viz.models.FieldRef": "a value inside a spec",
    "viz.models.DataRef": "a value inside a spec",
    "viz.models.Downsampling": "a value inside a spec's integrity block",
    "viz.models.Transform": "a value inside a spec",
    "viz.models.Scale": "a value inside a spec",
    "viz.models.AxisTruncation": "a value inside a spec",
    "viz.models.Axis": "a value inside a spec",
    "viz.models.Legend": "a value inside a spec",
    "viz.models.Theme": "a value inside a spec",
    "viz.models.Integrity": "a value inside a spec",
    "viz.models.ChartSpec": "the specification a caller builds; render() draws it",
    "viz.palettes.PaletteError": "an exception type",
    "viz.render.RenderError": "an exception type",
    "viz.render.RenderResult": "a returned value: the written path and its figures",
    "viz.templates.DatasetContract": "a value a caller passes to build()",
}


def capabilities() -> tuple[Capability, ...]:
    """Every capability, in the order this module declares them."""
    return CAPABILITIES


def register(
    registry: MutableMapping[str, Callable[..., Any]] | None = None,
) -> dict[str, Callable[..., Any]]:
    """The execution table: capability name -> the callable that performs it.

    With no argument the table is fresh and belongs to the caller. With a
    mapping the entries are added to it, so a host holding one registry for
    several packages passes it in and keeps collecting.
    """
    table: dict[str, Callable[..., Any]] = {
        capability.name: capability.call for capability in CAPABILITIES
    }
    if registry is not None:
        registry.update(table)
    return table


def resolve(name: str) -> Callable[..., Any]:
    """One capability's callable by name, refusing a name this package does not have."""
    for capability in CAPABILITIES:
        if capability.name == name:
            return capability.call
    known = ", ".join(capability.name for capability in CAPABILITIES)
    raise KeyError(f"{name!r} is not a viz capability; known: {known}")
