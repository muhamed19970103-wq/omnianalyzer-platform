"""The registry: the five extension points, and the one way to call into one.

One ordering rule holds for every format plugin: a built-in kind wins the
suffixes this build already reads, and a plugin answers for the suffixes the
build does not know. A plugin that claims ``.csv`` or ``.ofx`` still loads and
can still be called by name; it just never becomes the reader for that suffix.
The order is applied where a path turns into a kind
(``omni.imports.service.detect_kind``), not here, and it is kept because the
screens are built on the shape the built-in readers write.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from omni.plugins.loader import scan
from omni.plugins.manifest import ManifestError, PluginKind, PluginManifest
from omni.plugins.sandbox import DEFAULT_TIMEOUT_S, PluginFailure, PluginResult, run_in_sandbox


@dataclass
class PluginRegistry:
    """Which plugins this build knows, grouped by the extension point they fill."""

    _by_kind: dict[PluginKind, dict[str, PluginManifest]] = field(default_factory=dict)

    @classmethod
    def from_directory(cls, root: Path) -> tuple[PluginRegistry, tuple[str, ...]]:
        """Load every runnable plugin under ``root``, and hand back the refusals too."""
        registry = cls()
        scanned = scan(root)
        for manifest in scanned.plugins:
            registry.add(manifest)
        return registry, scanned.refused

    def add(self, manifest: PluginManifest) -> None:
        """Register one plugin; a second plugin with the same id is a mistake, not a merge."""
        for known in self._by_kind.values():
            if manifest.plugin_id in known:
                # An id names one plugin across every extension point, not one per
                # kind: two plugins answering to the same name cannot be called by name.
                raise ManifestError(f"two plugins share the id {manifest.plugin_id!r}")
        bucket = self._by_kind.setdefault(manifest.kind, {})
        bucket[manifest.plugin_id] = manifest

    def of_kind(self, kind: PluginKind) -> tuple[PluginManifest, ...]:
        """Every plugin that fills one extension point, by id."""
        return tuple(self._by_kind.get(kind, {}).values())

    def kinds(self) -> tuple[PluginKind, ...]:
        """The extension points that actually have a plugin behind them."""
        return tuple(kind for kind, bucket in self._by_kind.items() if bucket)

    def get(self, plugin_id: str) -> PluginManifest:
        """One plugin by id, or a failure that names it."""
        for bucket in self._by_kind.values():
            found = bucket.get(plugin_id)
            if found is not None:
                return found
        raise PluginFailure(f"no plugin registered as {plugin_id!r}")

    def call(
        self,
        plugin_id: str,
        payload: dict[str, Any] | None = None,
        timeout_s: float = DEFAULT_TIMEOUT_S,
    ) -> PluginResult:
        """Run one plugin's call out of process and report what came back."""
        return run_in_sandbox(self.get(plugin_id), payload, timeout_s=timeout_s)

    def __len__(self) -> int:
        """How many plugins are registered."""
        return sum(len(bucket) for bucket in self._by_kind.values())
