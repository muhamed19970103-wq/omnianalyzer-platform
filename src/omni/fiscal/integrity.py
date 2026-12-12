"""Check every shipped tax pack, and every source behind it, at start-up.

A pack that will not load, a source whose bytes no longer match the recorded
SHA-256, a pack edited after release: each of those makes a tax figure untrustworthy
and none of them shows up by itself. This module is the one call an entry point
makes so the state is counted and reported instead of assumed. A source the pack
cites but never stored is reported as unstored, not as verified. No network is
used here.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from omni.core.frozen import resource_root
from omni.fiscal.packlock import check as ledger_check
from omni.fiscal.packlock import read_ledger
from omni.fiscal.packs import PackError, load_pack
from omni.fiscal.sourcecheck import check_sources

__all__ = [
    "ARCHIVE_FILES",
    "LEDGER",
    "MANIFEST",
    "PACK_FILES",
    "PackCheck",
    "check",
    "default_root",
    "ledger_problems",
    "manifest_problems",
    "read_manifest",
    "summary",
]

#: The packs that answer tax questions today.
PACK_FILES: tuple[str, ...] = (
    "config/packs/eg-vat-2026.json",
    "config/packs/eg-wht-2026.json",
    "omni/fiscal/data/eg-income-2026.json",
    "omni/fiscal/data/eg-income-91-2005.json",
    "config/packs/accounting-eg-2026.json",
)
#: Replaced versions kept on disk so the ledger can be verified against them.
ARCHIVE_FILES: tuple[str, ...] = (
    "config/packs/eg-vat-2026.2.0.json",
    "config/packs/eg-vat-2026.2.1.json",
    "config/packs/eg-vat-2026.2.2.json",
    "config/packs/eg-vat-2026.2.3.json",
    "config/packs/eg-vat-2026.2.4.json",
    "config/packs/eg-vat-2026.2.5.json",
    "config/packs/eg-vat-2026.2.6.json",
    "config/packs/eg-vat-2026.2.7.json",
    "config/packs/eg-vat-2026.2.8.json",
    "config/packs/accounting-eg-2026.1.0.json",
    "config/packs/accounting-eg-2026.2.0.json",
    "config/packs/eg-wht-2026.2.0.json",
    "config/packs/eg-wht-2026.2.1.json",
    "config/packs/eg-wht-2026.2.2.json",
    "config/packs/eg-wht-2026.2.3.json",
    "config/packs/eg-wht-2026.2.4.json",
    "omni/fiscal/data/eg-income-2026.1.0.json",
    "omni/fiscal/data/eg-income-2026.1.1.json",
    "omni/fiscal/data/eg-income-2026.1.2.json",
    "omni/fiscal/data/eg-income-2026.1.3.json",
    "omni/fiscal/data/eg-income-2026.1.4.json",
    "omni/fiscal/data/eg-income-2026.1.5.json",
    "omni/fiscal/data/eg-income-2026.1.6.json",
    "omni/fiscal/data/eg-income-91-2005-2026.1.0.json",
    "omni/fiscal/data/eg-income-91-2005-2026.1.1.json",
    "omni/fiscal/data/eg-income-91-2005-2026.1.2.json",
    "omni/fiscal/data/eg-income-91-2005-2026.1.3.json",
)
LEDGER = "omni/fiscal/data/pack-ledger.json"
#: Stored copies of documents a released pack cites by url and hash only.
MANIFEST = "docs/sources/source-manifest.json"


@dataclass(frozen=True)
class PackCheck:
    """What one pack file and its sources look like right now."""

    file: str
    pack_id: str | None
    version: str | None
    loaded: bool
    error: str | None
    sources: int
    stored: int
    broken: tuple[str, ...]
    unstored: tuple[str, ...]
    provisional: bool

    @property
    def clean(self) -> bool:
        """True when the pack loaded, every stored source matched, and none is broken."""
        return self.loaded and not self.broken

    def to_dict(self) -> dict[str, Any]:
        """Canonical, JSON-safe form."""
        return {
            "file": self.file,
            "pack_id": self.pack_id,
            "version": self.version,
            "loaded": self.loaded,
            "error": self.error,
            "sources": self.sources,
            "stored": self.stored,
            "broken": list(self.broken),
            "unstored": list(self.unstored),
            "provisional": self.provisional,
            "clean": self.clean,
        }


def data_root(root: Path) -> Path:
    """المجلد اللي جواه ``omni/``: ``src`` في الشجرة، والجذر في المبنية.

    الـspec بيحط `omni/fiscal/data` في ``_internal/omni/fiscal/data``، فالمسار
    النسبي من الجذر هو ``omni/fiscal/data``. في الشجرة الملفات في ``src/omni``،
    والـspec بياخدها من هناك. قبل كده المسار كان مكتوب ``src/omni/fiscal/data``
    في الكود، فالمبنية كانت بتدوّر على ``_internal/src/omni/fiscal/data`` اللي
    مش موجود، و``packs`` كان بيقول ٣ من ٥ والليدجر مش بيتحل.
    """
    src = root / "src"
    return src if (src / "omni").is_dir() else root


def pack_path(root: Path, relative: str) -> Path:
    """ملف حزمة على القرص: ملفات ``omni/`` من `data_root`، والباقي من الجذر."""
    if relative.startswith("omni/"):
        return data_root(root) / relative
    return root / relative


def default_root() -> Path:
    """Where the packs live, from source and from a built application."""
    return resource_root()


def _provisional(raw: dict[str, Any]) -> bool:
    if raw.get("provisional") is True:
        return True
    return any(entry.get("provisional") is True for entry in raw.get("rates") or ())


def read_manifest(root: str | Path | None = None) -> dict[str, dict[str, Any]]:
    """Stored copies of cited documents, keyed ``"<pack_id>:<source_id>"``."""
    base = Path(root) if root is not None else default_root()
    try:
        raw = json.loads((base / MANIFEST).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    documents = raw.get("documents")
    if not isinstance(documents, list):
        return {}
    found: dict[str, dict[str, Any]] = {}
    for entry in documents:
        if isinstance(entry, dict) and entry.get("pack_id") and entry.get("source_id"):
            found[f"{entry['pack_id']}:{entry['source_id']}"] = entry
    return found


def manifest_problems(root: str | Path | None = None) -> list[str]:
    """Problems with the stored-copy manifest itself (empty = clean)."""
    base = Path(root) if root is not None else default_root()
    problems: list[str] = []
    cited: dict[str, dict[str, Any]] = {}
    for relative in PACK_FILES:
        try:
            raw = json.loads(pack_path(base, relative).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        for source in raw.get("sources") or ():
            if isinstance(source, dict) and source.get("id"):
                cited[f"{raw.get('pack_id')}:{source['id']}"] = source
    for key, entry in read_manifest(base).items():
        if key not in cited:
            problems.append(f"{key} is in the manifest but no shipped pack cites it")
            continue
        path = base / str(entry.get("local_file") or "")
        if not entry.get("local_file") or not path.is_file():
            problems.append(f"{key} has no stored file at {entry.get('local_file')!r}")
            continue
        if str(entry.get("sha256")) != str(cited[key].get("document_sha256")):
            problems.append(f"{key} manifest hash disagrees with the pack's hash")
    return problems


def _stored_paths(
    root: Path, pack_id: str | None, pack_sources: Mapping[str, Mapping[str, Any]]
) -> dict[str, str]:
    """Where each cited document is stored, for sources the pack carries no file for."""
    manifest = read_manifest(root)
    paths: dict[str, str] = {}
    for source_id, source in pack_sources.items():
        if source.get("local_file") or source.get("file_ar"):
            continue
        entry = manifest.get(f"{pack_id}:{source_id}")
        if not entry or not entry.get("local_file"):
            continue
        if str(entry.get("sha256")) != str(source.get("document_sha256")):
            # the hash disagrees: manifest_problems() reports it, and it is not evidence
            continue
        paths[source_id] = str(entry["local_file"])
    return paths


def _check_one(root: Path, relative: str) -> PackCheck:
    path = pack_path(root, relative)
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        return PackCheck(relative, None, None, False, str(error), 0, 0, (), (), False)
    try:
        pack = load_pack(path)
    except PackError as error:
        return PackCheck(
            relative,
            str(raw.get("pack_id") or "") or None,
            str(raw.get("version") or "") or None,
            False,
            str(error),
            0,
            0,
            (),
            (),
            _provisional(raw),
        )
    checks = check_sources(pack, root, _stored_paths(root, pack.pack_id, pack.sources))
    broken = tuple(c.source_id for c in checks if c.status in {"mismatch", "missing_file"})
    unstored = tuple(c.source_id for c in checks if c.status == "no_local_file")
    return PackCheck(
        relative,
        pack.pack_id,
        pack.version,
        True,
        None,
        len(checks),
        sum(1 for c in checks if c.ok),
        broken,
        unstored,
        _provisional(raw),
    )


def check(root: str | Path | None = None) -> tuple[PackCheck, ...]:
    """Check every shipped pack; nothing here raises."""
    base = Path(root) if root is not None else default_root()
    return tuple(_check_one(base, relative) for relative in PACK_FILES)


def ledger_problems(root: str | Path | None = None) -> list[str]:
    """Problems between the shipped ledger and the pack files on disk (empty = clean)."""
    base = Path(root) if root is not None else default_root()
    paths = [pack_path(base, relative) for relative in (*PACK_FILES, *ARCHIVE_FILES)]
    present: list[str | Path] = [path for path in paths if path.is_file()]
    return ledger_check(read_ledger(pack_path(base, LEDGER)), present)


def summary(root: str | Path | None = None) -> dict[str, Any]:
    """Counts a screen, a report or a test can print: packs, sources, problems."""
    base = Path(root) if root is not None else default_root()
    packs = check(base)
    problems = ledger_problems(base)
    return {
        "root": str(base),
        "packs": len(packs),
        "loaded": sum(1 for pack in packs if pack.loaded),
        "clean": sum(1 for pack in packs if pack.clean),
        "provisional_packs": sum(1 for pack in packs if pack.provisional),
        "sources": sum(pack.sources for pack in packs),
        "sources_stored": sum(pack.stored for pack in packs),
        "sources_broken": [f"{pack.pack_id}:{name}" for pack in packs for name in pack.broken],
        "sources_unstored": [f"{pack.pack_id}:{name}" for pack in packs for name in pack.unstored],
        "ledger_problems": problems,
        "manifest_problems": manifest_problems(base),
        "by_pack": [pack.to_dict() for pack in packs],
    }
