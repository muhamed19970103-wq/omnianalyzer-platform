"""The five extension points, and the one way the host reaches each of them.

The registry knows which plugins exist; this module knows what each extension
point is *for*. A format plugin answers with rows, an analyzer plugin with
metrics, a domain pack with a rule pack document, a chart type with the mark it
stands for, and a report template with headings in both languages. Each answer
is checked here before the host's own engine sees it, so a plugin that returns
the wrong shape is a named failure rather than a broken table, chart or report.

Nothing in this module imports a host engine: the answer is plain data, and the
module that owns the engine decides what to do with it. That keeps plugins a
leaf layer and keeps the sandbox the only way in.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from omni.plugins.manifest import PluginKind, PluginManifest
from omni.plugins.registry import PluginRegistry
from omni.plugins.sandbox import PluginFailure

#: How a plugin-backed file kind names itself, so it never collides with a built-in.
PLUGIN_KIND_PREFIX = "plugin:"

_lock = threading.Lock()
_active: PluginRegistry | None = None


def set_active_registry(registry: PluginRegistry | None) -> None:
    """Make ``registry`` the one the host consults, or clear it with ``None``.

    The composition root calls this once when it loads the plugins folder, so a
    screen or a command does not have to thread a registry through every call.
    """
    global _active  # noqa: PLW0603 - one process-wide handle, set at startup
    with _lock:
        _active = registry


def active_registry() -> PluginRegistry | None:
    """The registry the host is using, or ``None`` when no plugins are loaded."""
    with _lock:
        return _active


def _require_registry() -> PluginRegistry:
    """The active registry, or a failure that says no plugins are loaded."""
    registry = active_registry()
    if registry is None:
        raise PluginFailure("no plugin registry is loaded, so no plugin can be called")
    return registry


def provides(manifest: PluginManifest, key: str) -> tuple[str, ...]:
    """The values a manifest declares under ``provides[key]``."""
    for name, values in manifest.provides:
        if name == key:
            return values
    return ()


def plugin_kind(manifest: PluginManifest) -> str:
    """The file kind a format plugin answers for."""
    return f"{PLUGIN_KIND_PREFIX}{manifest.plugin_id}"


def plugin_for_suffix(suffix: str) -> PluginManifest | None:
    """The format plugin that claims ``suffix``, if one is loaded.

    Suffixes are compared lower-cased with their dot, the way the built-in
    ``SUPPORTED_KINDS`` table keys them. This reports the claim only: the caller
    that maps a path to a reader (``omni.imports.service.detect_kind``) asks the
    built-in table first, so a built-in kind always wins and a plugin cannot take
    over a format this build already reads.
    """
    registry = active_registry()
    if registry is None:
        return None
    wanted = suffix.lower()
    for manifest in registry.of_kind(PluginKind.FORMAT):
        if wanted in {item.lower() for item in provides(manifest, "suffixes")}:
            return manifest
    return None


def kind_for_suffix(suffix: str) -> str | None:
    """The plugin-backed kind for ``suffix``, or ``None`` when no plugin claims it."""
    manifest = plugin_for_suffix(suffix)
    return None if manifest is None else plugin_kind(manifest)


def _answer(result_ok: bool, value: Any, error: str, what: str) -> dict[str, Any]:
    """Turn a plugin result into the object every extension point validates."""
    if not result_ok:
        raise PluginFailure(f"{what}: {error}")
    if not isinstance(value, dict):
        raise PluginFailure(f"{what}: the answer must be an object, not {type(value).__name__}")
    return value


def _string_tuple(value: Any, what: str, field_name: str) -> tuple[str, ...]:
    """A list of strings from a plugin answer, or a failure naming the field."""
    if not isinstance(value, (list, tuple)):
        raise PluginFailure(f"{what}: {field_name} must be a list of strings")
    items = []
    for item in value:
        if not isinstance(item, str):
            raise PluginFailure(f"{what}: {field_name} holds {item!r}, which is not a string")
        items.append(item)
    return tuple(items)


def _string(value: Any, what: str, field_name: str) -> str:
    """A non-empty string from a plugin answer, or a failure naming the field."""
    if not isinstance(value, str) or not value.strip():
        raise PluginFailure(f"{what}: {field_name} must be a non-empty string")
    return value


def _number(value: Any, what: str, field_name: str) -> float:
    """A finite number from a plugin answer, refusing bools and strings."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise PluginFailure(f"{what}: {field_name} must be a number, not {value!r}")
    return float(value)


@dataclass(frozen=True)
class FormatAnswer:
    """Rows a format plugin read out of a file, before the host loads them."""

    columns: tuple[str, ...]
    rows: tuple[tuple[Any, ...], ...]
    row_count: int
    notes: tuple[str, ...] = ()


@dataclass(frozen=True)
class AnalyzerAnswer:
    """Metrics an analyzer plugin computed, each one a number it named."""

    metrics: dict[str, float]
    notes: tuple[str, ...] = ()


@dataclass(frozen=True)
class ChartTypeAnswer:
    """A plugin's chart type, expressed as a mark this build can draw."""

    name: str
    mark: str
    defaults: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ReportTemplateAnswer:
    """A plugin's report skeleton: headings in both languages, and no numbers."""

    profession: str
    title_ar: str
    title_en: str
    sections_ar: tuple[str, ...]
    sections_en: tuple[str, ...]


def call_format(plugin_id: str, path: Path, limit: int | None = None) -> FormatAnswer:
    """Ask a format plugin for the rows of ``path``, all of them when ``limit`` is None."""
    what = f"format plugin {plugin_id!r}"
    result = _require_registry().call(plugin_id, {"path": str(path), "limit": limit})
    answer = _answer(result.ok, result.value, result.error, what)
    columns = _string_tuple(answer.get("columns"), what, "columns")
    raw_rows = answer.get("rows")
    if not isinstance(raw_rows, (list, tuple)):
        raise PluginFailure(f"{what}: rows must be a list of rows")
    rows: list[tuple[Any, ...]] = []
    for row in raw_rows:
        if not isinstance(row, (list, tuple)):
            raise PluginFailure(f"{what}: a row must be a list, not {type(row).__name__}")
        rows.append(tuple(row))
    count = answer.get("row_count", len(rows))
    if isinstance(count, bool) or not isinstance(count, int) or count < 0:
        raise PluginFailure(f"{what}: row_count must be a whole number, not {count!r}")
    notes = _string_tuple(answer.get("notes", []), what, "notes")
    return FormatAnswer(columns=columns, rows=tuple(rows), row_count=count, notes=notes)


def call_analyzer(
    plugin_id: str, columns: tuple[str, ...], rows: tuple[tuple[Any, ...], ...]
) -> AnalyzerAnswer:
    """Run an analyzer plugin over a table the host already holds."""
    what = f"analyzer plugin {plugin_id!r}"
    payload = {"columns": list(columns), "rows": [list(row) for row in rows]}
    result = _require_registry().call(plugin_id, payload)
    answer = _answer(result.ok, result.value, result.error, what)
    raw_metrics = answer.get("metrics")
    if not isinstance(raw_metrics, dict):
        raise PluginFailure(f"{what}: metrics must be an object of name to number")
    metrics = {
        str(name): _number(value, what, f"metrics.{name}") for name, value in raw_metrics.items()
    }
    notes = _string_tuple(answer.get("notes", []), what, "notes")
    return AnalyzerAnswer(metrics=metrics, notes=notes)


def call_domain_pack(plugin_id: str) -> dict[str, Any]:
    """The rule pack document a domain-pack plugin hands to the rules loader."""
    what = f"domain pack plugin {plugin_id!r}"
    result = _require_registry().call(plugin_id, {})
    return _answer(result.ok, result.value, result.error, what)


def call_chart_type(plugin_id: str) -> ChartTypeAnswer:
    """The mark and defaults a chart-type plugin declares."""
    what = f"chart type plugin {plugin_id!r}"
    result = _require_registry().call(plugin_id, {})
    answer = _answer(result.ok, result.value, result.error, what)
    name = answer.get("name")
    mark = answer.get("mark")
    if not isinstance(name, str) or not name.strip():
        raise PluginFailure(f"{what}: name must be a non-empty string")
    if not isinstance(mark, str) or not mark.strip():
        raise PluginFailure(f"{what}: mark must be a non-empty string")
    defaults = answer.get("defaults", {})
    if not isinstance(defaults, dict):
        raise PluginFailure(f"{what}: defaults must be an object")
    return ChartTypeAnswer(name=name, mark=mark, defaults=dict(defaults))


def call_report_template(plugin_id: str) -> ReportTemplateAnswer:
    """The headings a report-template plugin contributes, in both languages."""
    what = f"report template plugin {plugin_id!r}"
    result = _require_registry().call(plugin_id, {})
    answer = _answer(result.ok, result.value, result.error, what)
    profession = _string(answer.get("profession"), what, "profession")
    title_ar = _string(answer.get("title_ar"), what, "title_ar")
    title_en = _string(answer.get("title_en"), what, "title_en")
    sections_ar = _string_tuple(answer.get("sections_ar"), what, "sections_ar")
    sections_en = _string_tuple(answer.get("sections_en"), what, "sections_en")
    if not sections_ar or not sections_en:
        raise PluginFailure(f"{what}: a template needs at least one heading in each language")
    if len(sections_ar) != len(sections_en):
        raise PluginFailure(
            f"{what}: {len(sections_ar)} Arabic headings against {len(sections_en)} English ones"
        )
    return ReportTemplateAnswer(
        profession=profession,
        title_ar=title_ar,
        title_en=title_en,
        sections_ar=sections_ar,
        sections_en=sections_en,
    )
