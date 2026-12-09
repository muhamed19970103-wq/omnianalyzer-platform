"""Finding plugins on disk: a folder of folders, each with a manifest."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from omni.plugins.manifest import MANIFEST_NAME, ManifestError, PluginManifest, parse_manifest
from omni.plugins.sdk import refusal


@dataclass(frozen=True)
class ScanResult:
    """What a folder held: runnable plugins, and the ones refused with the reason."""

    plugins: tuple[PluginManifest, ...]
    refused: tuple[str, ...]


def scan(root: Path) -> ScanResult:
    """Every plugin under ``root``, with each refusal named rather than hidden."""
    from omni.core.licence import check  # noqa: PLC0415 - the leaf asks the hook, not the layer above

    check("plugins")
    if not root.is_dir():
        return ScanResult(plugins=(), refused=(f"{root} is not a folder",))
    plugins: list[PluginManifest] = []
    refused: list[str] = []
    for folder in sorted(path for path in root.iterdir() if path.is_dir()):
        manifest_path = folder / MANIFEST_NAME
        if not manifest_path.is_file():
            refused.append(f"{folder.name}: no {MANIFEST_NAME}")
            continue
        try:
            manifest = parse_manifest(manifest_path)
        except ManifestError as error:
            refused.append(f"{folder.name}: {error}")
            continue
        reason = refusal(manifest)
        if reason is not None:
            refused.append(f"{folder.name}: {reason}")
            continue
        plugins.append(manifest)
    return ScanResult(plugins=tuple(plugins), refused=tuple(refused))


def discover(root: Path) -> tuple[PluginManifest, ...]:
    """The runnable plugins under ``root``."""
    return scan(root).plugins
