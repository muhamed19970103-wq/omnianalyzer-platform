"""Two different functions must not answer to one name in one module.

`omni.format.numbers.number_text` and `omni.branding.money.number_text` were two
functions with different signatures and one name. A file that imported both kept
whichever came last, and nothing failed: the money column simply stopped showing
its two decimals. The merge that produced `assurance_screen.py` did exactly that,
and only a hand reading of the file caught it.

This test reads every module in `src/` the way the interpreter does and refuses a
file that binds one name to two different things, whatever the reason. It is the
whole family of that mistake, not the one incident.
"""

from __future__ import annotations

import ast
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src" / "omni"

#: Files allowed to bind one name to two different symbols, and why. Keep this
#: list by name, with a reason: an entry is a decision someone made, not a pass.
ALLOWED: dict[str, str] = {}


def _bound_names(path: Path) -> list[tuple[str, str]]:
    """Every name this module binds from an import, with where it came from."""
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    bound: list[tuple[str, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            module = node.module or ""
            if node.level:
                module = "." * node.level + module
            for alias in node.names:
                local = alias.asname or alias.name
                bound.append((local, f"{module}.{alias.name}"))
        elif isinstance(node, ast.Import):
            for alias in node.names:
                local = alias.asname or alias.name.split(".")[0]
                bound.append((local, alias.name))
    return bound


def _offenders(path: Path) -> list[str]:
    """The names this module binds twice from two different places."""
    seen: dict[str, set[str]] = {}
    for local, origin in _bound_names(path):
        seen.setdefault(local, set()).add(origin)
    return [
        f"{local} <- {sorted(origins)}"
        for local, origins in sorted(seen.items())
        if len(origins) > 1
    ]


def test_no_module_binds_one_name_to_two_different_symbols() -> None:
    """A module that does this has already lost one of the two, silently."""
    found: dict[str, list[str]] = {}
    for path in sorted(SRC.rglob("*.py")):
        relative = str(path.relative_to(SRC))
        if relative in ALLOWED:
            continue
        offenders = _offenders(path)
        if offenders:
            found[relative] = offenders
    assert found == {}, found


def test_the_scan_sees_a_namesake_it_must_refuse(tmp_path: Path) -> None:
    """The rule is only worth its name if it fires on the shape it refuses."""
    sample = tmp_path / "sample.py"
    sample.write_text(
        "from omni.format.numbers import number_text\n"
        "from omni.branding.money import number_text\n",
        encoding="utf-8",
    )
    assert _offenders(sample), "الفحص ماشافش الاسم المكرر"


def test_the_scan_accepts_the_same_symbol_twice(tmp_path: Path) -> None:
    """Importing one function twice is noise, not a collision."""
    sample = tmp_path / "sample.py"
    sample.write_text(
        "from omni.format.numbers import number_text\n"
        "from omni.format.numbers import number_text\n",
        encoding="utf-8",
    )
    assert _offenders(sample) == []


def _top_level_functions(path: Path) -> list[str]:
    """Every function this module defines at module level."""
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    return [
        node.name for node in tree.body if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    ]


#: Function names allowed to exist in more than one module, with the reason.
#: A name belongs here only when the two functions really are different jobs
#: that happen to share a word, and the entry says what separates them.
SAME_NAME_ALLOWED: dict[str, str] = {
    # Existing pairs, each two different jobs that share a word. None of them is
    # a converter pair like `arabic_digits` was: none can be swapped for the
    # other and still run. Recorded here rather than renamed in a patch that is
    # about digits.
    "money": "bank/model.py parses a bank figure; fiscal/money.py is the fiscal money type",
    "parse_amount": "three parsers, one per input format (cross-source, ERP, extract)",
    "plan": "assistant/commands.py plans a command; imports/service.py plans an import",
    "register": "five registries, one per subsystem, each registering its own thing",
    "render": "schema_export.py writes a schema; viz/render.py draws a chart",
    "report": "budget, plugin limits and validation findings each build their own report",
    "require": "activation checks a licence; guards checks a commercial rule",
    "similarity": "dedup compares rows; normalize compares text",
    "verify_source": "connectors checks a provenance reference; project_file checks a file",
    "write_licence": "commercial/licence.py and licensing/mint.py mint different artefacts",
    "as_decimal": "fiscal/money.py and validation/arithmetic.py each coerce their own value type",
    "conflict_report": (
        "normalization/conflicts.py and rules/conflicts.py report different conflicts"
    ),
    "check": (
        "licence, leakage, tolerance, integrity, packlock and withholding each check "
        "their own thing"
    ),
    "detect_kind": (
        "imports/service.py sniffs an import; readers/structured.py sniffs a file layout"
    ),
    "explain": (
        "each connector explains its own connection error; failures.py explains a screen failure"
    ),
    "file_sha256": "five modules hash their own artefact; none of them is a general helper yet",
    "find_conflicts": "normalization/conflicts.py and rules/conflicts.py find different conflicts",
    "load_rules": "classify, risk and withholding each load their own rule set",
    # Same hazard as `arabic_digits`, not a different job: open, see DF-27.
    "fold_digits": "DF-27 - extract/normalize.py and values/text.py both fold digits",
    "format_amount": "DF-27 - three modules format an amount, three ways",
    "format_number": "DF-27 - ui/components/numbers.py and viz/shaping.py both format a number",
}


def _import_origins() -> dict[str, set[str]]:
    """For every imported name, the modules `src/` imports it from."""
    origins: dict[str, set[str]] = {}
    for path in sorted(SRC.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module:
                for alias in node.names:
                    origins.setdefault(alias.name, set()).add(node.module)
    return origins


def _function_homes() -> dict[str, list[str]]:
    """Every public function name, and the modules that define it."""
    homes: dict[str, list[str]] = {}
    for path in sorted(SRC.rglob("*.py")):
        for name in _top_level_functions(path):
            if not name.startswith("_"):
                homes.setdefault(name, []).append(str(path.relative_to(SRC)))
    return homes


def test_no_function_name_is_defined_in_two_modules_and_imported() -> None:
    """`arabic_digits` was one name two modules defined differently.

    `omni.branding.counts.arabic_digits` took an int and
    `omni.viz.shaping.arabic_digits` took a string, and both were imported by
    name. A caller reading `from ... import arabic_digits` could not tell which
    one it had, and the wrong one either crashed or silently produced the wrong
    digits. Classes that share a name in different modules are not this hazard:
    the per-file check above catches the one way that hurts, importing both.
    """
    homes = _function_homes()
    origins = _import_origins()
    found: dict[str, list[str]] = {}
    for name, places in sorted(homes.items()):
        if len(places) < 2 or name in SAME_NAME_ALLOWED:
            continue
        if len(origins.get(name, set())) > 1:
            found[name] = sorted(places)
    assert found == {}, found
