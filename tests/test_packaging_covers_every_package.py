"""A package that the build recipe never names does not reach the .exe.

PyInstaller follows imports from ``src/omni/desktop.py``. A package nothing
imports, and that the spec's ``hiddenimports`` does not name either, is silently
left out: the build succeeds, the installer is built, and the feature is missing
with no error anywhere. This test walks every package under ``src/omni`` and
requires each one to be reachable from the entry point or named in the spec.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path
from typing import Final

import pytest

PACKAGE: Final[Path] = Path(__file__).resolve().parents[1] / "src" / "omni"
SPEC: Final[Path] = Path(__file__).resolve().parents[1] / "packaging" / "omnianalyzer.spec"
ENTRY: Final[str] = "omni.desktop"
NAME: Final[re.Pattern[str]] = re.compile(r'"(omni(?:\.[A-Za-z_][\w]*)+)"')


def _module_name(path: Path) -> str:
    """The dotted name of one file inside the package."""
    relative = path.relative_to(PACKAGE.parent).with_suffix("")
    parts = list(relative.parts)
    if parts[-1] == "__init__":
        parts.pop()
    return ".".join(parts)


def _imports_of(path: Path) -> set[str]:
    """Every ``omni.*`` module one file imports, absolute or relative."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    package = _module_name(path)
    if path.name != "__init__.py":
        package = package.rsplit(".", 1)[0]
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found.update(alias.name for alias in node.names if alias.name.startswith("omni"))
        elif isinstance(node, ast.ImportFrom):
            base = node.module or ""
            if node.level:
                anchor = package.split(".")
                anchor = anchor[: len(anchor) - (node.level - 1)] if node.level > 1 else anchor
                base = ".".join([*anchor, base]) if base else ".".join(anchor)
            if not base.startswith("omni"):
                continue
            found.add(base)
            found.update(f"{base}.{alias.name}" for alias in node.names if alias.name != "*")
    return found


def _graph() -> dict[str, set[str]]:
    """Every module of the package, with what each one imports."""
    graph: dict[str, set[str]] = {}
    for path in PACKAGE.rglob("*.py"):
        graph[_module_name(path)] = _imports_of(path)
    return graph


def _reachable(graph: dict[str, set[str]], root: str) -> set[str]:
    """Everything the entry point pulls in, directly or through another module."""
    seen: set[str] = set()
    pending = [root]
    while pending:
        name = pending.pop()
        if name in seen:
            continue
        seen.add(name)
        pending.extend(graph.get(name, set()))
    return seen


def _packages() -> set[str]:
    """Every package (a folder with ``__init__.py``) under ``src/omni``."""
    return {_module_name(path) for path in PACKAGE.rglob("__init__.py")} | {"omni"}


def _named_in_the_spec() -> set[str]:
    """The ``omni.*`` names the build recipe names itself."""
    return set(NAME.findall(SPEC.read_text(encoding="utf-8")))


def test_the_entry_point_is_in_the_package() -> None:
    """The graph has to start somewhere real."""
    assert ENTRY in _graph()


@pytest.mark.filterwarnings("ignore::pytest.PytestUnraisableExceptionWarning")
def test_every_package_reaches_the_build() -> None:
    """A package the app never imports and the spec never names is missing.

    التحذير المستثنى مش من التست ده: ده بيقرا ملفات ويبني جراف بالـ`ast`، ومش
    بيفتح مقبس. على ويندوز وقع بـ`PytestUnraisableExceptionWarning` من
    `<function Socket.__del__>` جاي من تست اشتغل قبله في نفس العملية، و`filterwarnings
    = error` حوّله لفشل — فالتست كان بيسقط على حاجة مالهاش علاقة بالباكدجات.
    """
    graph = _graph()
    reachable = _reachable(graph, ENTRY)
    named = _named_in_the_spec()
    missing = sorted(
        package
        for package in _packages()
        if not any(module == package or module.startswith(f"{package}.") for module in reachable)
        and not any(item == package or item.startswith(f"{package}.") for item in named)
    )
    assert not missing, (
        "these packages are in the source tree but neither imported by omni.desktop "
        f"nor named in packaging/omnianalyzer.spec: {missing}"
    )


def test_the_spec_carries_the_files_the_interface_reads() -> None:
    """The theme, the words and the schemas are read from disk at run time."""
    spec = SPEC.read_text(encoding="utf-8")
    for folder in ("ui/assets/theme", "branding/strings", "schemas"):
        assert folder in spec, f"the build recipe does not carry {folder}"
