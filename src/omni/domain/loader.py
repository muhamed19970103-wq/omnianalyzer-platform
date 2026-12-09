"""Load every domain pack once, at the entry point, and say what came back.

``registry.py`` names the packs and imports their modules on request. Naming is
not loading: until a composition root calls something here, no pack module is
ever imported in a real run, so the packs are dead weight in the build. This
module is the one call an entry point makes at start-up. It resolves every pack
once, keeps the result, and reports a module that will not import instead of
hiding it. No network is used here.
"""

from __future__ import annotations

import importlib
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

from omni.domain.registry import PACKS, DomainPack

__all__ = ["PackLoad", "load_all", "loaded", "reset", "summary"]


@dataclass(frozen=True)
class PackLoad:
    """What happened when one pack was loaded."""

    pack_id: str
    title_ar: str
    modules: tuple[str, ...]
    missing: tuple[str, ...]

    @property
    def whole(self) -> bool:
        """True when every module of the pack imported."""
        return not self.missing

    @property
    def loaded_modules(self) -> int:
        """How many of the pack's modules imported."""
        return len(self.modules) - len(self.missing)

    def to_dict(self) -> dict[str, Any]:
        """Canonical, JSON-safe form."""
        return {
            "pack_id": self.pack_id,
            "title_ar": self.title_ar,
            "modules": len(self.modules),
            "loaded_modules": self.loaded_modules,
            "missing": list(self.missing),
            "whole": self.whole,
        }


def _load_one(pack: DomainPack) -> PackLoad:
    missing: list[str] = []
    for module in pack.modules:
        try:
            importlib.import_module(module)
        except ImportError:  # a missing module is reported, never raised past here
            missing.append(module)
    return PackLoad(pack.pack_id, pack.title_ar, pack.modules, tuple(missing))


@lru_cache(maxsize=1)
def _load_once() -> tuple[PackLoad, ...]:
    """Import every pack of the registry once, for the life of the process."""
    return tuple(_load_one(pack) for pack in PACKS)


def load_all(*, force: bool = False) -> tuple[PackLoad, ...]:
    """Import every pack and keep the result; ``force`` imports them again.

    A start-up hook must not be able to take the application down, so a module
    that will not import is recorded in :attr:`PackLoad.missing` and nothing is
    raised.
    """
    if force:
        _load_once.cache_clear()
    return _load_once()


def loaded() -> tuple[PackLoad, ...] | None:
    """The last load, or ``None`` when nothing has loaded a pack yet."""
    return _load_once() if _load_once.cache_info().currsize else None


def reset() -> None:
    """Forget the last load, so a test can watch a fresh one."""
    _load_once.cache_clear()


def summary() -> dict[str, Any]:
    """Counts a screen, a report or a test can print: packs, modules, missing."""
    packs = load_all()
    return {
        "loaded": True,
        "packs": len(packs),
        "packs_whole": sum(1 for pack in packs if pack.whole),
        "modules": sum(len(pack.modules) for pack in packs),
        "modules_loaded": sum(pack.loaded_modules for pack in packs),
        "missing": {pack.pack_id: list(pack.missing) for pack in packs if pack.missing},
        "by_pack": [pack.to_dict() for pack in packs],
    }
