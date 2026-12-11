"""Enforce the layer model of docs/architecture.md with the AST.

A layer violation is a design regression that a human review misses and a test
does not. This test parses every module of ``omni`` and fails when a module
imports a package from a higher layer than its own.
"""

from __future__ import annotations

import ast
import json
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[1] / "src" / "omni"

#: package -> layer number. Lower may be imported by higher, never the reverse.
#: package -> layer number. Lower may be imported by higher, never the reverse.
#: The number is the longest dependency path from `core`: a package sits one
#: step above the highest package it imports, so the table is read off the
#: real import graph rather than declared by hand. A band comment names what
#: a number means; the comment beside a package says what that package does.
LAYERS: dict[str, int] = {
    # layer 0 - plain names and values: the bottom of the stack, imports nothing of ours.
    "branding": 0,  # branding: a build's name, mark and accent as plain data
    "core": 0,  # core: names, errors, settings; nothing above it
    "format": 0,  # format: one number written the same way on every surface
    "templates": 0,  # templates: dashboard data in the designer's own file format
    "trust": 0,  # trust: what a number is (fact, computed, suggestion) and how sure
    # layer 1 - identity and provenance of a value: who said it, when, and from where.
    "audit": 1,  # audit: the trail of who changed what
    "licensing": 1,  # licensing: verifies a signed file, answers feature questions
    "lineage": 1,  # lineage: where a value came from
    "plugins": 1,  # plugins: a leaf; the host runs one in its own process
    "provenance": 1,  # provenance: source and time of a value
    "readers": 1,  # readers: office, mail and structured files into outlines and tables
    "security": 1,  # security: who may do what, and what counts as private
    "values": 1,  # values: typed cell values
    # layer 2 - datasets, rules and the commercial/licensing answers read off them.
    "commercial": 2,  # commercial: where an installation stands, from a signed local file
    "dataset": 2,  # dataset: the table itself
    "rules": 2,  # rules: the dated rule packs a check reads
    # layer 3 - storage and the engines that read or write a table: extract, normalization, viz.
    # bank reads raw statement files and produces records, the same work as extract.
    "bank": 3,  # bank: OFX, MT940 and CAMT.053 into one statement record
    "extract": 3,  # extract: raw bytes into values
    "normalization": 3,  # normalization: a raw value into a comparable one, from dated tables
    "oplog": 3,  # oplog: executes datasets
    "personas": 3,  # personas: the five tasks a persona runs over a sample project
    "samples": 3,  # samples: small deterministic frames for the first screens
    "storage": 3,  # storage: bytes for datasets and versions
    "viz": 3,  # viz: charts over a table
    # layer 4 - judging a table: ingest, connectors, validation (normalization + checks).
    "connectors": 4,  # connectors: read external databases, write nothing; imports reads them
    "ingest": 4,  # ingest: raw bytes into datasets
    "validation": 4,  # validation: checks, checksums and arithmetic over normalized values
    # layer 5 - analysis: statistics and reports over a checked table.
    "analysis": 5,  # analysis: statistics over a checked table, owning no storage
    # layer 6 - assurance: the audit findings a checked ledger produces.
    "assurance": 6,  # assurance: audit findings over a ledger, owning no storage
    # layer 7 - domain packs: fiscal, engineering, business, datasci, reporting,
    # plus the names in domain.
    "business": 7,  # business: ratios, variances and cash flow from ledger figures
    "datasci": 7,  # datasci: checks a dataset and a model against its claimed methodology
    "domain": 7,  # domain: the six pack names, loaded only when asked for
    "engineering": 7,  # engineering: engineering answers from dated tables
    "fiscal": 7,  # fiscal: ledger and tax answers from rules packs
    "reporting": 7,  # reporting: renders computed numbers with their sources
    # layer 8 - imports: read a file, run it through normalization + validation,
    # hand back a preview.
    "imports": 8,  # imports: reads a file, runs the normalization + validation gate
    # layer 9 - surfaces a script calls: api and cli.
    "api": 9,  # api: the entry points a script calls
    "cli": 9,  # cli: the composition root; exempt from the rule, listed anyway
    # layer 10 - process surfaces: service answers HTTP, batch runs api over
    # many files.
    "batch": 10,  # batch: runs the api over many files
    "service": 10,  # service: answers HTTP calls by calling the api
    # layer 11 - the desktop interface and the notebook front end: they paint, they own no storage.
    # assistant turns a command into the steps the operation log would run, shows them for
    # review, and stops: it paints nothing, executes nothing and makes no network call.
    "assistant": 11,  # assistant: a command into operation-log steps, shown for review only
    "notebook": 11,  # notebook: shapes what api and batch produced for a notebook front end
    "ui": 11,  # ui: draws what the layers below computed; calls assurance and analysis directly
}

#: Modules allowed to import from anywhere: they are the composition root.
EXEMPT: frozenset[str] = frozenset({"schema_export", "cli"})


def _modules() -> list[Path]:
    """Modules."""
    return sorted(path for path in SRC.rglob("*.py") if "__pycache__" not in path.parts)


def _package_of(path: Path) -> str | None:
    """Package of."""
    relative = path.relative_to(SRC)
    if len(relative.parts) == 1:
        return None
    return relative.parts[0]


def _imported_omni_packages(path: Path) -> set[str]:
    """Imported omni packages."""
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            if node.module == "omni" or node.module.startswith("omni."):
                parts = node.module.split(".")
                if len(parts) > 1:
                    found.add(parts[1])
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.startswith("omni."):
                    found.add(alias.name.split(".")[1])
    return found


def test_every_package_is_assigned_to_a_layer() -> None:
    """Every package is assigned to a layer."""
    packages = {_package_of(path) for path in _modules()} - {None}
    undeclared = packages - set(LAYERS)
    assert not undeclared, f"packages without a declared layer: {sorted(undeclared)}"
    missing = {name for name in LAYERS if not (SRC / name).is_dir()}
    assert not missing, f"declared layers without a package directory: {sorted(missing)}"


@pytest.mark.parametrize("path", _modules(), ids=lambda path: str(path.relative_to(SRC)))
def test_imports_point_downwards_only(path: Path) -> None:
    """Imports point downwards only."""
    package = _package_of(path)
    if package is None or package in EXEMPT or path.stem in EXEMPT:
        return
    own_layer = LAYERS[package]
    violations = {
        imported: LAYERS[imported]
        for imported in _imported_omni_packages(path)
        if imported in LAYERS and LAYERS[imported] > own_layer
    }
    assert not violations, (
        f"{path.relative_to(SRC)} is in layer {own_layer} ({package}) but imports "
        f"higher layers {violations}"
    )


def test_no_class_defines_the_same_method_twice() -> None:
    """A class may not define the same method name twice.

    Python keeps the last definition and drops the first without a word, so a
    merge that leaves two copies of a method compiles, imports and runs, and the
    behaviour of the copy that lost simply disappears. Measured 2026-12-11: the
    UI patch merged into this tree left ``DashboardScreen`` with two
    ``resizeEvent`` methods, one moving the resize grips and one scaling the
    engine picture. Nothing failed; the grips just stopped following the window.
    The AST sees both definitions, which is why this is checked here and not by
    a runtime test.
    """
    duplicates: list[str] = []
    for path in _modules():
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.ClassDef):
                continue
            counts: dict[str, int] = {}
            for item in node.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    counts[item.name] = counts.get(item.name, 0) + 1
            duplicates.extend(
                f"{path.relative_to(SRC)}::{node.name}.{name} defined {count} times"
                for name, count in counts.items()
                if count > 1
            )
    assert not duplicates, duplicates


#: أول حرف في أي نص واجهة عربي لازم يبان في مكانه الصح على الشاشة.
_ARABIC_RANGE = ("\u0600", "\u06ff")
_DIGITS = set("0123456789٠١٢٣٤٥٦٧٨٩")


def _ui_strings() -> list[tuple[str, str]]:
    """كل نص واجهة في الكتالوج: (المفتاح، النص)."""
    root = SRC / "branding" / "strings"
    found: list[tuple[str, str]] = []
    for path in sorted(root.glob("*.json")):
        for key, value in json.loads(path.read_text(encoding="utf-8")).items():
            if isinstance(value, str):
                found.append((f"{path.stem}:{key}", value))
    return found


def _is_arabic(text: str) -> bool:
    """هل النص فيه حروف عربية؟ (الإنجليزي بيتكتب من الشمال، فالقاعدة مش بتخصه)."""
    return any(_ARABIC_RANGE[0] <= character <= _ARABIC_RANGE[1] for character in text)


def test_no_ui_string_starts_with_a_digit() -> None:
    """ممنوع نص واجهة عربي يبدأ برقم من غير كلمة قبله.

    الجملة اللي بتبدأ برقم («٥ صفوف: ...») بتترسم من الشمال في Qt فيقلب ترتيبها
    كله، وعلامة الاتجاه RLM لوحدها مش كافية — اتشاف في لقطة شاشة مش في الكود.
    الحل إن الجملة تبدأ بكلمة («النتيجة: ٥ صفوف ...»).
    """
    offenders = [
        (key, value)
        for key, value in _ui_strings()
        if _is_arabic(value) and value.strip() and value.strip()[0] in _DIGITS
    ]
    assert offenders == []
