"""Bill-of-materials roll-up.

A BOM is a list of parent-child edges with a quantity per edge. The roll-up
explodes every level, multiplies down the path, and sums per leaf item. A cycle
is refused with the path that closes it, because a cycle has no finite total,
and a child with no parent is reported as a root rather than silently dropped.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

__all__ = ["BomError", "explode"]


class BomError(ValueError):
    """Raised when a BOM cannot be exploded as given."""


@dataclass(frozen=True)
class _Edge:
    parent: str
    child: str
    quantity: Decimal


def _dec(value: object, name: str) -> Decimal:
    if isinstance(value, Decimal):
        return value
    if isinstance(value, float):
        raise BomError(f"{name} is a float; pass a str or Decimal")
    return Decimal(str(value))


def explode(
    edges: Iterable[Mapping[str, Any]], *, root: str, multiplier: str | Decimal = "1"
) -> dict[str, Any]:
    """Explode the BOM from ``root`` and report totals per item and level.

    Each edge is ``{"parent": ..., "child": ..., "quantity": ...}``. The result
    carries the total quantity of every item reached, the depth at which each
    was first reached, and the paths used, so a wrong roll-up can be traced.
    """
    parsed: list[_Edge] = []
    children: dict[str, list[_Edge]] = {}
    seen_parents: set[str] = set()
    all_nodes: set[str] = set()
    for index, row in enumerate(edges):
        for field in ("parent", "child", "quantity"):
            if field not in row:
                raise BomError(f"edge {index} is missing {field!r}")
        quantity = _dec(row["quantity"], f"quantity[{index}]")
        if quantity <= Decimal("0"):
            raise BomError(f"edge {index} has a non-positive quantity")
        edge = _Edge(str(row["parent"]), str(row["child"]), quantity)
        parsed.append(edge)
        children.setdefault(edge.parent, []).append(edge)
        seen_parents.add(edge.parent)
        all_nodes.update((edge.parent, edge.child))

    if root not in all_nodes:
        raise BomError(f"root {root!r} does not appear in any edge")

    totals: dict[str, Decimal] = {}
    depth: dict[str, int] = {}
    paths: list[dict[str, Any]] = []

    def walk(node: str, factor: Decimal, level: int, path: tuple[str, ...]) -> None:
        if node in path:
            raise BomError("cycle in BOM: " + " -> ".join([*path, node]))
        depth.setdefault(node, level)
        edges = children.get(node, [])
        if not edges:
            totals[node] = totals.get(node, Decimal("0")) + factor
            paths.append({"path": list(path), "leaf": node, "quantity": str(factor)})
            return
        for edge in edges:
            paths.append(
                {"path": [*path, node], "leaf": edge.child, "quantity": str(factor * edge.quantity)}
            )
            walk(edge.child, factor * edge.quantity, level + 1, (*path, node))

    walk(root, _dec(multiplier, "multiplier"), 0, ())

    roots = sorted(all_nodes - seen_parents)
    return {
        "root": root,
        "edges": len(parsed),
        "items": len(all_nodes),
        "totals": {key: str(value) for key, value in sorted(totals.items())},
        "depth": {key: depth[key] for key in sorted(depth)},
        "paths": paths,
        "other_roots": [node for node in roots if node != root],
    }
