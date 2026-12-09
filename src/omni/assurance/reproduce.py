"""Reproducibility: canonical JSON, a result hash, and a two-run comparison.

A result that cannot be produced twice cannot be audited. The hash is taken over a
canonical form (sorted keys, no whitespace, decimals as strings), so two runs that
produce the same numbers produce the same hash even if the code built the dict in a
different order.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from decimal import Decimal
from hashlib import sha256
from typing import Any


def canonical(value: Any) -> str:
    """The canonical JSON text of a value: sorted keys, no whitespace, decimals as strings."""
    return json.dumps(_plain(value), sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _plain(value: Any) -> Any:
    if isinstance(value, Decimal):
        return format(value, "f")
    if isinstance(value, dict):
        return {str(key): _plain(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set, frozenset)):
        items = [_plain(item) for item in value]
        return sorted(items, key=canonical) if isinstance(value, (set, frozenset)) else items
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


def result_hash(value: Any) -> str:
    """The SHA-256 of the canonical form."""
    return sha256(canonical(value).encode("utf-8")).hexdigest()


def run_twice(run: Callable[[], Any]) -> dict[str, object]:
    """Run a callable twice and compare the two hashes."""
    first = result_hash(run())
    second = result_hash(run())
    return {"first": first, "second": second, "identical": first == second}
