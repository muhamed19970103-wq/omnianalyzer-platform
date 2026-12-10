"""P21-22: every parser in the tree has a fuzz target, and the list cannot go stale.

The matrix in ``hostile.py`` covers the formats; this test covers the *functions*. It reads the
source of the parser packages and insists that every function that takes a file path or raw bytes
and returns parsed content is either in ``READERS`` (so the matrix drives it) or in ``EXCLUDED``
with the reason it is not fuzzed. A parser added tomorrow fails here until one of the two happens.

Nothing here runs a parser: it is a coverage check over the registry, so it costs no time.
"""

from __future__ import annotations

import ast
from pathlib import Path

from tests.fuzz.readers import ALIASES, READERS

SRC = Path(__file__).resolve().parents[2] / "src" / "omni"

#: The packages that turn bytes a user supplied into something the app reads.
PARSER_PACKAGES = (
    "readers/",
    "ingest/",
    "extract/",
    "bank/",
    "connectors/",
    "dataset/",
    "plugins/",
    "imports/",
)

#: The name shapes a parser is recognised by, so a helper called ``_clean`` is not one.
PARSER_PREFIXES = ("read_", "open_", "parse_", "detect_", "sniff", "load_")

#: Parsers with no target, and why. Every entry is a decision, not an oversight.
EXCLUDED: dict[str, str] = {
    "ingest/readers.py:read_bytes": (
        "reads a file into memory and parses nothing; the matrix covers it through every reader "
        "that calls it"
    ),
    "connectors/drift.py:load_contract": (
        "a connector contract is configuration the user writes for their own database, not an "
        "import format; its refusal path is covered by tests/test_connectors_drift.py"
    ),
}


def _takes_untrusted_input(node: ast.FunctionDef) -> bool:
    """True when the first parameter is a path or raw bytes."""
    if not node.args.args:
        return False
    annotation = ast.unparse(node.args.args[0].annotation) if node.args.args[0].annotation else ""
    return "Path" in annotation or "bytes" in annotation


def _parsers() -> dict[str, str]:
    """Every parser function in the parser packages, as ``module.function``."""
    found: dict[str, str] = {}
    for path in sorted(SRC.rglob("*.py")):
        relative = path.relative_to(SRC).as_posix()
        if "__pycache__" in relative or not relative.startswith(PARSER_PACKAGES):
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in tree.body:
            if not isinstance(node, ast.FunctionDef) or node.name.startswith("_"):
                continue
            if not node.name.startswith(PARSER_PREFIXES) or not _takes_untrusted_input(node):
                continue
            found[f"{relative}:{node.name}"] = node.name
    return found


def test_every_parser_is_registered_or_excluded_with_a_reason() -> None:
    """A parser with neither a target nor a reason is a hole in the matrix."""
    missing = sorted(
        f"{where} ({name})"
        for where, name in _parsers().items()
        if ALIASES.get(where, name) not in READERS and where not in EXCLUDED
    )

    assert not missing, (
        "these parsers have no fuzz target and no stated reason: "
        + ", ".join(missing)
        + ". Add one to tests/fuzz/readers.py and a Target to tests/fuzz/hostile.py, or add it "
        "to EXCLUDED in this file with the reason."
    )


def test_every_registered_reader_is_used_by_a_target() -> None:
    """A reader in the registry that no target drives is a target that silently does nothing."""
    from tests.fuzz import hostile  # noqa: PLC0415 - imported for the matrix only

    driven = {target.name for target in hostile.TARGETS}
    idle = sorted(set(READERS) - driven)

    assert not idle, f"readers registered but never driven by a target: {', '.join(idle)}"


def test_the_exclusions_are_real_parsers() -> None:
    """An exclusion that names nothing is a comment pretending to be a decision."""
    parsers = set(_parsers())
    stale = sorted(where for where in EXCLUDED if where not in parsers)

    assert not stale, f"exclusions that match no parser: {', '.join(stale)}"
