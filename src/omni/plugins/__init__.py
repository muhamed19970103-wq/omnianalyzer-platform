"""Plugins: a versioned contract, discovered from a folder, run out of process.

A plugin is a folder with a ``plugin.json`` manifest and a Python module that
answers one call. Nothing here imports plugin code into the application: the
plugin runs in its own process with its own copy of the interpreter, so a plugin
that crashes, hangs or corrupts its own state leaves the application standing.
"""

from omni.plugins.limits import DEFAULT_LIMITS, PluginLimits, not_enforced, report
from omni.plugins.loader import discover
from omni.plugins.manifest import ManifestError, PluginKind, PluginManifest
from omni.plugins.sandbox import PluginFailure, PluginResult, run_in_sandbox
from omni.plugins.sdk import SDK_MIN_VERSION, SDK_VERSION, compatible, refusal

__all__ = [
    "DEFAULT_LIMITS",
    "SDK_MIN_VERSION",
    "SDK_VERSION",
    "ManifestError",
    "PluginFailure",
    "PluginKind",
    "PluginLimits",
    "PluginManifest",
    "PluginResult",
    "compatible",
    "discover",
    "not_enforced",
    "refusal",
    "report",
    "run_in_sandbox",
]
