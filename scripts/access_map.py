"""Every module in the package, and whether a user can reach it.

The complaint is not that code is missing: it is that the code is there and the
buttons are dead. A module nothing imports is a feature nobody can press, and no
amount of green unit tests changes that. This reads the source and answers one
question per module: is there a path to it from a screen (``omni.desktop``) or
from a command (``omni.cli.main``), and if so, what is that path?

It is a graph, not a guess: every import in the package is an edge, the two entry
points are the roots, and a module is reachable when a path exists. The shortest
path is reported so the route can be read: ``omni.desktop -> omni.ui.app ->
omni.ui.shell -> omni.assurance``.

Usage:
    python scripts/access_map.py --root . --report access-map.json
    python scripts/access_map.py --root . --markdown access-map.md
"""

from __future__ import annotations

import argparse
import ast
import json
import sys
from collections import deque
from pathlib import Path
from typing import Any

#: The two ways a person reaches this program.
ROOTS = {"ui": "omni.desktop", "cli": "omni.cli.main"}

#: The order the packs matter in, from the one that is sold first.
PACK_ORDER = (
    "omni.audit",
    "omni.assurance",
    "omni.fiscal",
    "omni.reporting",
    "omni.business",
    "omni.engineering",
    "omni.datasci",
    "omni.rules",
    "omni.validation",
    "omni.normalization",
    "omni.imports",
    "omni.extract",
    "omni.storage",
    "omni.analysis",
    "omni.provenance",
    "omni.security",
    "omni.notebook",
    "omni.batch",
    "omni.api",
    "omni.service",
    "omni.plugins",
    "omni.domain",
    "omni.connectors",
    "omni.lineage",
    "omni.viz",
    "omni.ui",
    "omni.commercial",
    "omni.licensing",
    "omni.support",
    "omni.templates",
    "omni.samples",
    "omni.oplog",
    "omni.dataset",
)


def _modules(root: Path) -> dict[str, Path]:
    """Every module in the package, by its dotted name."""
    package = root / "src" / "omni"
    found: dict[str, Path] = {}
    for path in sorted(package.rglob("*.py")):
        parts = list(path.relative_to(package.parent).with_suffix("").parts)
        if parts[-1] == "__init__":
            parts.pop()
        found[".".join(parts)] = path
    return found


def _imports(path: Path) -> set[str]:
    """The ``omni`` modules one file imports, at module level and inside functions."""
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except SyntaxError:
        return set()
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names if alias.name.startswith("omni"))
        elif isinstance(node, ast.ImportFrom) and node.module and node.module.startswith("omni"):
            names.add(node.module)
            names.update(f"{node.module}.{alias.name}" for alias in node.names)
    return names


def _edges(modules: dict[str, Path]) -> dict[str, set[str]]:
    """A module's imports, narrowed to modules that exist in this package."""
    known = set(modules)
    graph: dict[str, set[str]] = {}
    for name, path in modules.items():
        targets = set()
        for imported in _imports(path):
            if imported in known:
                targets.add(imported)
                continue
            # ``from omni.x import y`` where y is a module, not a name in x.
            for candidate in (f"{imported}",):
                if candidate in known:
                    targets.add(candidate)
            parts = imported.split(".")
            for cut in range(len(parts), 0, -1):
                prefix = ".".join(parts[:cut])
                if prefix in known:
                    targets.add(prefix)
                    break
        graph[name] = targets
    return graph


def _paths(graph: dict[str, set[str]], start: str) -> dict[str, list[str]]:
    """The shortest import path from one root to every module it can reach.

    Importing ``omni.assurance.engine`` runs ``omni/assurance/__init__.py`` first,
    so a module's parent packages are on the route and their own imports run too.
    The route to a package is the module that pulled it in, then the package: it
    reads as what happens, not as a directory tree.
    """
    if start not in graph:
        return {}
    seen: dict[str, list[str]] = {start: [start]}
    queue = deque([start])

    def visit(name: str, route: list[str]) -> None:
        if name not in seen:
            seen[name] = route
            queue.append(name)

    while queue:
        current = queue.popleft()
        route = seen[current]
        for target in sorted(graph.get(current, ())):
            visit(target, [*route, target])
        parts = current.split(".")
        for cut in range(len(parts) - 1, 0, -1):
            parent = ".".join(parts[:cut])
            if parent in graph:
                visit(parent, [*route, parent])
    return seen


def _pack(name: str) -> str:
    """The pack a module belongs to: its two-level name."""
    parts = name.split(".")
    return ".".join(parts[:2]) if len(parts) > 1 else parts[0]


def build(root: Path) -> dict[str, Any]:
    """The map: every module, its routes, and the ones with none."""
    modules = _modules(root)
    graph = _edges(modules)
    routes = {kind: _paths(graph, start) for kind, start in ROOTS.items()}
    # Who imports a module directly, which is the difference between a screen that
    # uses it and a package __init__ that merely pulls it in on the way past.
    direct: dict[str, set[str]] = {}
    for name in modules:
        for target in graph.get(name, ()):
            direct.setdefault(target, set()).add(name)

    def _screen_side(importer: str) -> bool:
        return (
            importer.startswith("omni.ui.")
            or importer in ("omni.desktop", "omni.ui")
            or (importer.startswith("omni.cli"))
        )

    rows: list[dict[str, Any]] = []
    for name in sorted(modules):
        from_ui = routes["ui"].get(name)
        from_cli = routes["cli"].get(name)
        importers = direct.get(name, set())
        rows.append(
            {
                "module": name,
                "pack": _pack(name),
                "reachable": bool(from_ui or from_cli),
                "via": "ui" if from_ui else ("cli" if from_cli else ""),
                "route": " -> ".join(from_ui or from_cli or []),
                "imported_by_a_screen": any(_screen_side(item) for item in importers),
            }
        )
    orphans = [row for row in rows if not row["reachable"]]
    order = {name: position for position, name in enumerate(PACK_ORDER)}
    orphans.sort(key=lambda row: (order.get(row["pack"], len(PACK_ORDER)), row["module"]))
    counts: dict[str, dict[str, int]] = {}
    for row in rows:
        bucket = counts.setdefault(row["pack"], {"total": 0, "reachable": 0, "orphans": 0})
        bucket["total"] += 1
        bucket["reachable" if row["reachable"] else "orphans"] += 1
    return {
        "modules": len(rows),
        "reachable": len(rows) - len(orphans),
        "orphans": len(orphans),
        "no_screen_imports_it": len([row for row in rows if not row["imported_by_a_screen"]]),
        "packs": dict(sorted(counts.items(), key=lambda item: order.get(item[0], len(PACK_ORDER)))),
        "rows": rows,
        "orphan_rows": orphans,
    }


def markdown(report: dict[str, Any]) -> str:
    """The map as one readable file."""
    lines = [
        "# خريطة الوصول — كل موديول، وهل له طريق من شاشة أو أمر",
        "",
        f"- الموديولات: **{report['modules']}** · موصولة: **{report['reachable']}** · "
        f"غير موصولة: **{report['orphans']}**",
        f"- مفيش شاشة أو أمر بيستوردها مباشرة: **{report['no_screen_imports_it']}** "
        "(الموديول ممكن يكون موصول بس حد تاني اللي بينده عليه)",
        "",
        "## بالباك",
        "",
        "| الباك | الكلي | موصول | غير موصول |",
        "| --- | --- | --- | --- |",
    ]
    for pack, counts in report["packs"].items():
        lines.append(
            f"| `{pack}` | {counts['total']} | {counts['reachable']} | {counts['orphans']} |"
        )
    lines += [
        "",
        "## غير موصولة، بالترتيب اللي بيتسلّم بيه",
        "",
        "| الموديول | الباك |",
        "| --- | --- |",
    ]
    for row in report["orphan_rows"]:
        lines.append(f"| `{row['module']}` | `{row['pack']}` |")
    lines += ["", "## كل موديول وطريقه", "", "| الموديول | الطريق |", "| --- | --- |"]
    for row in report["rows"]:
        route = row["route"] or "**مفيش طريق**"
        mark = "" if row["imported_by_a_screen"] else " *(مفيش شاشة بتستورده مباشرة)*"
        lines.append(f"| `{row['module']}` | {route}{mark} |")
    return "\n".join(lines) + "\n"


def main() -> int:
    """Build the map and write it where it was asked for."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=".")
    parser.add_argument("--report", default="")
    parser.add_argument("--markdown", default="")
    arguments = parser.parse_args()
    root = Path(arguments.root).resolve()
    sys.path.insert(0, str(root / "src"))
    report = build(root)
    if arguments.report:
        Path(arguments.report).write_text(
            json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    if arguments.markdown:
        Path(arguments.markdown).write_text(markdown(report), encoding="utf-8")
    print(
        f"modules {report['modules']} · reachable {report['reachable']} · "
        f"orphans {report['orphans']}"
    )
    for row in report["orphan_rows"][:40]:
        print(f"  {row['pack']:24s} {row['module']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
