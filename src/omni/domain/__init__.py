"""Domain packs: one registry over the shared core.

A domain pack is a named bundle of capabilities built on the same ingestion,
provenance and analysis core. This registry only names the packs and points at
the modules that implement them; it holds no analysis logic, so a pack can never
fork core behaviour. Each entry resolves by import path, and a missing module
is reported instead of hidden. No network is used here.
"""

from __future__ import annotations

from omni.domain.loader import PackLoad, load_all, loaded, reset, summary
from omni.domain.registry import (
    PACKS,
    DomainError,
    DomainPack,
    get,
    names,
    resolve,
    unresolved,
)

__all__ = [
    "PACKS",
    "DomainError",
    "DomainPack",
    "PackLoad",
    "get",
    "load_all",
    "loaded",
    "names",
    "reset",
    "resolve",
    "summary",
    "unresolved",
]
