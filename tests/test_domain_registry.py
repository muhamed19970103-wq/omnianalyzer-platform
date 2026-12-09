"""The domain registry names six packs and every module behind them imports."""

from __future__ import annotations

import inspect

import pytest

from omni import domain
from omni.domain import registry


def test_the_six_packs_are_registered() -> None:
    assert domain.names() == (
        "audit",
        "accounting",
        "tax",
        "engineering",
        "business",
        "datascience",
    )


def test_every_module_of_every_pack_imports() -> None:
    assert domain.unresolved() == {}


def test_resolve_returns_the_modules() -> None:
    assert next(m.__name__ for m in domain.resolve("business")) == "omni.business.kpi"


def test_the_tax_pack_is_jurisdiction_bound_and_needs_review() -> None:
    pack = domain.get("tax")
    assert pack.jurisdiction_bound
    assert pack.needs_professional_review


def test_unknown_pack_is_an_error_not_a_default() -> None:
    with pytest.raises(domain.DomainError):
        domain.get("hr")


def test_a_pack_never_holds_logic_of_its_own() -> None:
    functions = [
        n
        for n, f in inspect.getmembers(registry, inspect.isfunction)
        if f.__module__ == registry.__name__
    ]
    assert sorted(functions) == ["get", "names", "resolve", "unresolved"]
