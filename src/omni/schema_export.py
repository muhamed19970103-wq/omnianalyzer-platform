"""Export the normative JSON Schemas of every Phase 0 contract.

The Python models in :mod:`omni.provenance`, :mod:`omni.lineage`,
:mod:`omni.rules` and :mod:`omni.viz` are the source of truth; this module
renders them as JSON Schema (draft 2020-12) into ``schemas/`` so that other
languages, plugin authors and CI can validate the same contracts without
importing Python.

``python -m omni.schema_export --check`` fails when the committed files drift
from the models, which is what the CI pipeline runs.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Final

from pydantic import BaseModel

from omni.lineage.models import LineageRecord
from omni.provenance.models import Provenance, SourceRef
from omni.rules.models import RulePack
from omni.viz.models import ChartSpec

SCHEMA_BASE_URI: Final[str] = "https://omnianalyzer.local/schemas"

#: name -> (model, one-line description). The name is also the file stem.
REGISTRY: Final[dict[str, tuple[type[BaseModel], str]]] = {
    "provenance": (Provenance, "Provenance record for a single value"),
    "source-ref": (SourceRef, "A source of a value with its SHA-256 digest"),
    "lineage-record": (LineageRecord, "A closed batch of lineage nodes and edges"),
    "rule-pack": (RulePack, "A versioned, sourced, testable rule pack"),
    "chart-spec": (ChartSpec, "A reproducible grammar-of-graphics chart specification"),
}


def build_schema(name: str) -> dict[str, Any]:
    """Return the JSON Schema document for one registered model."""
    try:
        model, description = REGISTRY[name]
    except KeyError as exc:
        raise KeyError(f"unknown schema {name!r}; known: {sorted(REGISTRY)}") from exc
    schema = model.model_json_schema()
    schema["$schema"] = "https://json-schema.org/draft/2020-12/schema"
    schema["$id"] = f"{SCHEMA_BASE_URI}/{name}.schema.json"
    schema["title"] = model.__name__
    schema["description"] = description
    return schema


def render(schema: dict[str, Any]) -> str:
    """Render a schema document as stable, sorted, UTF-8 text."""
    return json.dumps(schema, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def export_all(out_dir: Path) -> list[Path]:
    """Write every schema to ``out_dir`` and return the written paths."""
    out_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for name in sorted(REGISTRY):
        path = out_dir / f"{name}.schema.json"
        path.write_text(render(build_schema(name)), encoding="utf-8")
        written.append(path)
    return written


def find_drift(out_dir: Path) -> list[str]:
    """Return a human readable list of differences between disk and models."""
    problems: list[str] = []
    for name in sorted(REGISTRY):
        path = out_dir / f"{name}.schema.json"
        expected = render(build_schema(name))
        if not path.exists():
            problems.append(f"{path.name}: missing on disk")
            continue
        actual = path.read_text(encoding="utf-8")
        if actual != expected:
            problems.append(f"{path.name}: on-disk schema differs from the model")
    for path in sorted(out_dir.glob("*.schema.json")):
        if path.name.removesuffix(".schema.json") not in REGISTRY:
            problems.append(f"{path.name}: file has no registered model")
    return problems


def main(argv: list[str] | None = None) -> int:
    """CLI entry point for ``python -m omni.schema_export``."""
    parser = argparse.ArgumentParser(prog="omni-schema", description=__doc__)
    parser.add_argument(
        "--out",
        type=Path,
        default=Path("schemas"),
        help="output directory (default: schemas)",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="do not write; exit 1 if the committed schemas drift from the models",
    )
    args = parser.parse_args(argv)
    out_dir: Path = args.out
    if args.check:
        problems = find_drift(out_dir)
        if problems:
            for problem in problems:
                print(f"DRIFT {problem}", file=sys.stderr)
            print(
                f"{len(problems)} schema problem(s); run 'python -m omni.schema_export'",
                file=sys.stderr,
            )
            return 1
        print(f"schemas up to date ({len(REGISTRY)} files in {out_dir})")
        return 0
    written = export_all(out_dir)
    for path in written:
        print(f"wrote {path}")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
