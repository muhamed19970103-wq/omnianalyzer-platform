#!/usr/bin/env python3
"""Audit the dependency set: what is declared, what is installed, and what is risky.

Three checks, all of them facts about this machine rather than opinions:

1. **Declared vs installed** — every dependency in ``pyproject.toml`` is installed,
   and every installed distribution that the project depends on is declared.
2. **Bounds** — every declared requirement carries an upper bound. A range like
   ``>=1.0`` accepts any future major version, which is how a supply chain breaks
   silently; ``>=1.0,<2`` is the smallest thing that is not a promise to the future.
3. **Provenance** — no requirement points at a URL, a git ref or a local path.
   Those bypass the index and its metadata, and nothing here can audit them.

An advisory file (``--advisories``) may add known-bad versions: a small JSON list
of ``{"package": ..., "below": "x.y.z", "id": ..., "reason": ...}``. It ships
empty on purpose: a vulnerability feed that is written from memory is worse than
no feed, and the honest state is "no feed configured" rather than a green tick.
"""

from __future__ import annotations

import argparse
import json
import sys
import tomllib
from importlib import metadata
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
PYPROJECT = ROOT / "pyproject.toml"


def _canonical(name: str) -> str:
    """A distribution name in its normalised form, the way metadata compares them."""
    return name.strip().lower().replace("_", "-").replace(".", "-")


def _requirement_name(spec: str) -> str:
    """The bare package name from a requirement line such as ``polars>=1.0,<2``."""
    for separator in ("[", ">", "<", "=", "!", "~", ";", " "):
        if separator in spec:
            spec = spec.split(separator, 1)[0]
    return _canonical(spec)


def declared(path: Path = PYPROJECT) -> dict[str, list[str]]:
    """Every declared requirement, grouped by where it was declared."""
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    project = data.get("project", {})
    groups: dict[str, list[str]] = {"dependencies": list(project.get("dependencies", []))}
    for extra, items in sorted(project.get("optional-dependencies", {}).items()):
        groups[f"extra:{extra}"] = list(items)
    return groups


def installed() -> dict[str, str]:
    """Every distribution installed in this interpreter, by normalised name."""
    return {
        _canonical(dist.metadata["Name"] or ""): dist.version for dist in metadata.distributions()
    }


def check_bounds(requirements: list[str]) -> list[dict[str, Any]]:
    """Requirements without an upper bound, or pointing somewhere other than the index."""
    findings: list[dict[str, Any]] = []
    for requirement in requirements:
        if "@" in requirement or requirement.startswith(("-", "git+", "http")):
            findings.append({"kind": "provenance", "requirement": requirement})
            continue
        if "<" not in requirement and "==" not in requirement:
            findings.append({"kind": "unbounded", "requirement": requirement})
    return findings


def check_presence(
    groups: dict[str, list[str]], present: dict[str, str]
) -> tuple[list[str], list[str]]:
    """Declared-but-absent, split into what the package needs and what an extra adds.

    An extra that is not installed is the normal state of a machine that did not
    ask for it, so it is reported and does not fail the audit. A missing core
    dependency is a broken install and does fail it.
    """
    required = {_requirement_name(item) for item in groups.get("dependencies", [])}
    optional = {
        _requirement_name(item)
        for where, items in groups.items()
        if where.startswith("extra:")
        for item in items
    }
    missing_required = sorted(name for name in required if name not in present)
    missing_optional = sorted(name for name in optional if name not in present)
    return missing_required, missing_optional


def check_advisories(
    advisories: list[dict[str, Any]], present: dict[str, str]
) -> list[dict[str, Any]]:
    """Installed versions below a version the advisory file calls affected."""
    hits: list[dict[str, Any]] = []
    for advisory in advisories:
        name = _canonical(str(advisory.get("package", "")))
        version = present.get(name)
        if version is None:
            continue
        below = str(advisory.get("below", ""))
        if below and _version_tuple(version) < _version_tuple(below):
            hits.append(
                {
                    "kind": "advisory",
                    "package": name,
                    "installed": version,
                    "below": below,
                    "id": str(advisory.get("id", "")),
                    "reason": str(advisory.get("reason", "")),
                }
            )
    return hits


def _version_tuple(text: str) -> tuple[int, ...]:
    """A comparable tuple of the leading numbers in a version string."""
    numbers: list[int] = []
    for part in text.replace("-", ".").split("."):
        digits = "".join(character for character in part if character.isdigit())
        if not digits:
            break
        numbers.append(int(digits))
    return tuple(numbers)


def audit(*, pyproject: Path = PYPROJECT, advisories_path: Path | None = None) -> dict[str, Any]:
    """Run every check and return one report."""
    groups = declared(pyproject)
    present = installed()
    findings: list[dict[str, Any]] = []
    for where, requirements in groups.items():
        for finding in check_bounds(requirements):
            findings.append(dict(finding, group=where))
    missing_required, missing_optional = check_presence(groups, present)
    advisories: list[dict[str, Any]] = []
    if advisories_path is not None and advisories_path.is_file():
        advisories = list(json.loads(advisories_path.read_text(encoding="utf-8")))
    advisory_hits = check_advisories(advisories, present)
    requirements = [requirement for items in groups.values() for requirement in items]
    return {
        "declared": {where: len(items) for where, items in groups.items()},
        "declared_total": len(requirements),
        "installed_total": len(present),
        "missing_required": missing_required,
        "missing_optional": missing_optional,
        "findings": findings,
        "advisories_configured": advisories_path is not None and advisories_path.is_file(),
        "advisories": advisory_hits,
        "ok": not findings and not missing_required and not advisory_hits,
    }


def main(argv: list[str] | None = None) -> int:
    """Run the audit and print it; the exit code is 0 only when nothing was found."""
    parser = argparse.ArgumentParser(description="Audit declared and installed dependencies")
    parser.add_argument("--pyproject", type=Path, default=PYPROJECT)
    parser.add_argument("--advisories", type=Path, default=None)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    report = audit(pyproject=args.pyproject, advisories_path=args.advisories)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f"المعلن: {report['declared_total']} متطلب، المثبّت: {report['installed_total']}")
        for where, count in report["declared"].items():
            print(f"  {where}: {count}")
        print(
            f"ناقص من الأساسي: {len(report['missing_required'])} — "
            f"إضافات مش مثبتة: {len(report['missing_optional'])} — "
            f"ملاحظات: {len(report['findings'])}"
        )
        for finding in report["findings"]:
            print(f"  ! {finding['kind']}: {finding['requirement']} ({finding.get('group')})")
        if not report["advisories_configured"]:
            print("قاعدة الثغرات: مش مضبوطة (مفيش ملف advisories)")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
