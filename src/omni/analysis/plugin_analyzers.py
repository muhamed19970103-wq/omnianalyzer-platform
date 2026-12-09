"""Analyzer plugins: a metric the host did not ship, computed out of process.

The analysis layer owns what a number means, so a plugin analyzer is not allowed
to write into a dataset or a report by itself. It receives a table as plain rows
and hands back named numbers; this module is the only door between the two, and
it hands the caller the same shape every built-in analyzer returns.
"""

from __future__ import annotations

from typing import Any

from omni.plugins import extensions
from omni.plugins.extensions import AnalyzerAnswer
from omni.plugins.manifest import PluginKind, PluginManifest
from omni.plugins.sandbox import PluginFailure

__all__ = ["analyzer_plugins", "run_plugin_analyzer"]


def analyzer_plugins() -> tuple[PluginManifest, ...]:
    """The analyzer plugins this build has loaded, by id."""
    registry = extensions.active_registry()
    if registry is None:
        return ()
    return registry.of_kind(PluginKind.ANALYZER)


def run_plugin_analyzer(
    plugin_id: str,
    columns: tuple[str, ...],
    rows: tuple[tuple[Any, ...], ...],
) -> AnalyzerAnswer:
    """Run one analyzer plugin over ``rows`` and return the numbers it reported.

    The table crosses the process boundary as plain JSON, so a plugin never
    touches a frame, a connection or a file the host owns.
    """
    if not columns:
        raise PluginFailure("an analyzer needs at least one column")
    return extensions.call_analyzer(plugin_id, columns, rows)
