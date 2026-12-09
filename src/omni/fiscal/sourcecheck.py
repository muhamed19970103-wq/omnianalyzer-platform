"""Check a pack's recorded source hashes against the bytes on disk.

A pack says "this rate rests on a document with this SHA-256". Loading the pack
only checks that the hash is well formed. This module opens the stored file and
compares, so a source swapped or edited after the pack was reviewed is caught.
No network is used: the file must already be in the repository.
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from omni.fiscal.packs import RulePack

__all__ = ["SourceCheck", "check_sources"]


@dataclass(frozen=True)
class SourceCheck:
    """The outcome for one source."""

    source_id: str
    path: str | None
    status: str  # "match", "mismatch", "missing_file", "no_local_file"
    recorded: str
    actual: str | None

    @property
    def ok(self) -> bool:
        """True only when the file exists and its hash is the recorded one."""
        return self.status == "match"


def _local_paths(source: Mapping[str, Any]) -> list[str]:
    paths: list[str] = []
    for key in ("local_file", "file_ar"):
        if source.get(key):
            paths.append(str(source[key]))
    return paths


def check_sources(
    pack: RulePack,
    root: str | Path,
    stored: Mapping[str, str] | None = None,
) -> tuple[SourceCheck, ...]:
    """Hash every locally stored source of ``pack`` under ``root`` and compare.

    ``stored`` maps a source id to a copy kept outside the pack, for a released
    pack that cites a document by url and hash but carries no file of its own.
    A source with neither stays ``no_local_file``: unstored, not verified.
    """
    base = Path(root)
    results: list[SourceCheck] = []
    for source_id, source in pack.sources.items():
        recorded = str(source["document_sha256"])
        paths = _local_paths(source)
        if not paths and stored and stored.get(source_id):
            paths = [stored[source_id]]
        if not paths:
            results.append(SourceCheck(source_id, None, "no_local_file", recorded, None))
            continue
        for relative in paths:
            file_path = base / relative
            if not file_path.is_file():
                results.append(SourceCheck(source_id, relative, "missing_file", recorded, None))
                continue
            actual = hashlib.sha256(file_path.read_bytes()).hexdigest()
            status = "match" if actual == recorded else "mismatch"
            results.append(SourceCheck(source_id, relative, status, recorded, actual))
    return tuple(results)


def failures(checks: Iterable[SourceCheck]) -> list[SourceCheck]:
    """The checks that are a mismatch or a missing file."""
    return [c for c in checks if c.status in ("mismatch", "missing_file")]
