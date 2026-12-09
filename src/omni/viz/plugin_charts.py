"""Chart-type plugins: a new name for a mark the grammar already has.

The design file format and ``ChartSpec`` are fixed (DESIGN_VERSION 1), so a
plugin may not invent a mark. What it may do is name a chart the way its field
names it and say which mark that name means, plus the defaults that name
implies. A plugin chart type therefore renders through the same renderer as the
built-in ones, and a name that maps to a mark this build cannot draw is refused
with the renderer's own reason.
"""

from __future__ import annotations

from typing import Any

from omni.plugins import extensions
from omni.plugins.manifest import PluginKind, PluginManifest
from omni.plugins.sandbox import PluginFailure
from omni.viz.models import MarkType
from omni.viz.render import SUPPORTED_MARKS, UNSUPPORTED_REASON

__all__ = ["chart_type_plugins", "plugin_chart_types", "resolve_chart_type"]


def chart_type_plugins() -> tuple[PluginManifest, ...]:
    """The chart-type plugins this build has loaded, by id."""
    registry = extensions.active_registry()
    if registry is None:
        return ()
    return registry.of_kind(PluginKind.CHART_TYPE)


def resolve_chart_type(plugin_id: str) -> tuple[str, MarkType, dict[str, Any]]:
    """One plugin chart type as ``(name, mark, defaults)``, refusing what cannot be drawn."""
    answer = extensions.call_chart_type(plugin_id)
    try:
        mark = MarkType(answer.mark)
    except ValueError as error:
        allowed = ", ".join(item.value for item in MarkType)
        raise PluginFailure(
            f"chart type plugin {plugin_id!r}: mark {answer.mark!r} is not one of {allowed}"
        ) from error
    if mark not in SUPPORTED_MARKS:
        reason = UNSUPPORTED_REASON.get(mark, "no renderer yet")
        raise PluginFailure(
            f"chart type plugin {plugin_id!r}: {answer.name!r} maps to {mark.value!r}, "
            f"which this build cannot draw: {reason}"
        )
    return answer.name, mark, answer.defaults


def plugin_chart_types() -> dict[str, tuple[MarkType, dict[str, Any]]]:
    """Every loaded chart type by the name it publishes, with its mark and defaults.

    A plugin that fails is left out rather than stopping the list: the screen
    still offers the chart types that work, and the failure is reported by
    :func:`resolve_chart_type` when that one plugin is called by name.
    """
    found: dict[str, tuple[MarkType, dict[str, Any]]] = {}
    for manifest in chart_type_plugins():
        try:
            name, mark, defaults = resolve_chart_type(manifest.plugin_id)
        except PluginFailure:
            continue
        found[name] = (mark, defaults)
    return found
