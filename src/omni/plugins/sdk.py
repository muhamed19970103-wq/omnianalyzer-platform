"""The SDK contract: which versions this build speaks, and what matching means.

Two numbers, not one. ``SDK_VERSION`` is what this build speaks; a plugin that
declares something higher may call a function or expect a field that does not
exist here, so it is refused rather than half-run. ``SDK_MIN_VERSION`` is the
oldest declaration still understood: version 2 added the optional ``provides``
claims in the manifest and the typed answer shapes, and every answer version 1
plugins returned is still a valid version 2 answer, so a version 1 plugin runs
unchanged. Dropping that floor is a decision with a version number attached, not
an accident of a refactor.
"""

from __future__ import annotations

from omni.plugins.manifest import PluginManifest

#: What this build speaks. Raised only when the contract changes.
SDK_VERSION = 2

#: The oldest declaration this build still runs, and the reason it exists.
SDK_MIN_VERSION = 1


def compatible(manifest: PluginManifest) -> bool:
    """Whether this host can run a plugin that declares ``manifest.sdk_version``."""
    return SDK_MIN_VERSION <= manifest.sdk_version <= SDK_VERSION


def refusal(manifest: PluginManifest) -> str | None:
    """Why this build will not run the plugin, or ``None`` when it will."""
    if manifest.sdk_version > SDK_VERSION:
        return f"needs SDK {manifest.sdk_version}, this build speaks {SDK_VERSION}"
    if manifest.sdk_version < SDK_MIN_VERSION:
        return (
            f"was written for SDK {manifest.sdk_version}, and this build no longer "
            f"runs anything below {SDK_MIN_VERSION}"
        )
    return None
