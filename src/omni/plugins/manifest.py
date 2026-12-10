"""The plugin manifest: what a plugin promises before it is allowed to run."""

from __future__ import annotations

import json
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any

from omni.core.exceptions import OmniError

MANIFEST_NAME = "plugin.json"


class PluginKind(StrEnum):
    """The five extension points the SDK publishes."""

    FORMAT = "format"
    ANALYZER = "analyzer"
    DOMAIN_PACK = "domain_pack"
    CHART_TYPE = "chart_type"
    REPORT_TEMPLATE = "report_template"


class ManifestError(OmniError):
    """A manifest that cannot be trusted to describe a runnable plugin.

    An ``OmniError`` and not a bare ``ValueError``: a caller that catches ``ValueError`` around a
    manifest read also catches a bug inside the parser. It carries a code like every other
    deliberate refusal, so the screen can say what happened instead of showing a traceback.
    """

    def __init__(self, message: str, *, code: str = "OMNI-PLG-001") -> None:
        """Keep the default plugin code unless the caller names a narrower one."""
        super().__init__(message, code=code)


@dataclass(frozen=True)
class PluginManifest:
    """One plugin's identity, its contract version and the call it exposes."""

    plugin_id: str
    name: str
    version: str
    sdk_version: int
    kind: PluginKind
    entry: str
    directory: Path
    #: What the plugin claims before it is called, as ``(key, values)`` pairs.
    #: A format plugin declares ``suffixes`` so the host can match a file without
    #: starting a process for every extension it does not recognise. Kept as a
    #: tuple of tuples rather than a dict so a manifest stays hashable.
    provides: tuple[tuple[str, tuple[str, ...]], ...] = ()

    @property
    def callable_name(self) -> str:
        """The function the worker looks for in the entry module."""
        return "run"


_REQUIRED = ("id", "name", "version", "sdk_version", "kind", "entry")


def _parse_provides(raw: Any, path: Path) -> tuple[tuple[str, tuple[str, ...]], ...]:
    """Read ``provides``: a map of a claim name to the strings that claim holds."""
    if raw is None:
        return ()
    if not isinstance(raw, dict):
        raise ManifestError(f"{path}: provides must be an object, not {type(raw).__name__}")
    claims: list[tuple[str, tuple[str, ...]]] = []
    for key, values in raw.items():
        if not isinstance(values, list) or not all(isinstance(item, str) for item in values):
            raise ManifestError(f"{path}: provides.{key} must be a list of strings")
        claims.append((str(key), tuple(values)))
    return tuple(claims)


def parse_manifest(path: Path) -> PluginManifest:
    """Read ``plugin.json`` and refuse anything that is not a complete contract."""
    try:
        raw: Any = json.loads(path.read_text(encoding="utf-8"))
    except OSError as error:
        raise ManifestError(f"cannot read {path}: {error}") from error
    except UnicodeDecodeError as error:
        raise ManifestError(
            f"{path} is not UTF-8 text, so it cannot be a manifest",
            code="OMNI-PLG-002",
        ) from error
    except (json.JSONDecodeError, ValueError) as error:
        # ``ValueError`` and not only ``JSONDecodeError``: an integer past the interpreter's
        # digit limit is refused by ``int()`` with a bare ``ValueError`` from inside the parser.
        raise ManifestError(f"{path} is not valid JSON: {error}", code="OMNI-PLG-003") from error
    except RecursionError as error:
        raise ManifestError(
            f"{path} nests too deeply to be read as JSON",
            code="OMNI-PLG-004",
        ) from error
    if not isinstance(raw, dict):
        raise ManifestError(f"{path} must hold an object, not {type(raw).__name__}")
    missing = [key for key in _REQUIRED if not raw.get(key)]
    if missing:
        raise ManifestError(f"{path} is missing: {', '.join(missing)}")
    version = raw["sdk_version"]
    if not isinstance(version, int) or isinstance(version, bool):
        raise ManifestError(f"{path}: sdk_version must be an integer, not {version!r}")
    try:
        kind = PluginKind(str(raw["kind"]))
    except ValueError as error:
        allowed = ", ".join(item.value for item in PluginKind)
        raise ManifestError(f"{path}: kind {raw['kind']!r} is not one of {allowed}") from error
    return PluginManifest(
        plugin_id=str(raw["id"]),
        name=str(raw["name"]),
        version=str(raw["version"]),
        sdk_version=version,
        kind=kind,
        entry=str(raw["entry"]),
        directory=path.parent,
        provides=_parse_provides(raw.get("provides"), path),
    )
