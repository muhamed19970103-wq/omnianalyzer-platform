"""The registry itself: names, capabilities and the modules behind them."""

from __future__ import annotations

import importlib
from dataclasses import dataclass
from types import ModuleType

__all__ = ["PACKS", "DomainError", "DomainPack", "get", "names", "resolve", "unresolved"]


class DomainError(KeyError):
    """Raised for an unknown pack name."""


@dataclass(frozen=True)
class DomainPack:
    """A pack: id, title, the modules that implement it, and whether it is jurisdiction-bound."""

    pack_id: str
    title_ar: str
    title_en: str
    modules: tuple[str, ...]
    jurisdiction_bound: bool = False
    needs_professional_review: bool = False


PACKS: tuple[DomainPack, ...] = (
    DomainPack(
        "audit", "حزمة التدقيق", "Audit pack", ("omni.assurance", "omni.audit"), False, False
    ),
    DomainPack(
        "accounting",
        "حزمة المحاسبة",
        "Accounting pack",
        (
            "omni.fiscal.ledger",
            "omni.fiscal.bank",
            "omni.fiscal.mapping",
            "omni.fiscal.fx",
            "omni.fiscal.ratios",
            "omni.fiscal.consolidation",
            "omni.fiscal.variance",
            "omni.fiscal.depreciation",
            "omni.fiscal.framework",
        ),
        False,
        False,
    ),
    DomainPack(
        "tax",
        "حزمة الضرائب",
        "Tax pack (Egypt)",
        (
            "omni.fiscal.vat",
            "omni.fiscal.withholding",
            "omni.fiscal.recompute",
            "omni.fiscal.classify",
            "omni.fiscal.einvoice",
            "omni.fiscal.transferpricing",
            "omni.fiscal.risk",
            "omni.fiscal.auditfile",
            "omni.fiscal.incometax",
            "omni.fiscal.brackets",
            "omni.fiscal.settings",
            "omni.fiscal.sourcecheck",
            "omni.fiscal.packlock",
        ),
        True,
        True,
    ),
    DomainPack(
        "engineering",
        "حزمة الهندسة",
        "Engineering pack",
        (
            "omni.engineering.units",
            "omni.engineering.series",
            "omni.engineering.tolerance",
            "omni.engineering.bom",
            "omni.engineering.spc",
            "omni.engineering.reliability",
        ),
    ),
    DomainPack(
        "business",
        "حزمة الأعمال والإدارة",
        "Business pack",
        (
            "omni.business.kpi",
            "omni.business.cohorts",
            "omni.business.budget",
            "omni.business.cashflow",
            "omni.business.scenarios",
        ),
    ),
    DomainPack(
        "datascience",
        "حزمة علم البيانات",
        "Data-science pack",
        (
            "omni.datasci.leakage",
            "omni.datasci.baseline",
            "omni.datasci.explain",
            "omni.datasci.automl",
            "omni.datasci.tracking",
        ),
    ),
)


def names() -> tuple[str, ...]:
    """Pack ids in registry order."""
    return tuple(p.pack_id for p in PACKS)


def get(pack_id: str) -> DomainPack:
    """One pack by id; an unknown id is an error, not a default."""
    for pack in PACKS:
        if pack.pack_id == pack_id:
            return pack
    raise DomainError(f"unknown domain pack {pack_id!r}; known: {list(names())}")


def resolve(pack_id: str) -> tuple[ModuleType, ...]:
    """Import every module of a pack."""
    return tuple(importlib.import_module(name) for name in get(pack_id).modules)


def unresolved() -> dict[str, list[str]]:
    """Modules that fail to import, by pack; an empty dict means every pack is whole."""
    missing: dict[str, list[str]] = {}
    for pack in PACKS:
        for module in pack.modules:
            try:
                importlib.import_module(module)
            except ImportError:
                missing.setdefault(pack.pack_id, []).append(module)
    return missing
