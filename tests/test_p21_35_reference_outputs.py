"""P21-35: reference outputs are stored with how they were generated and the tool versions.

The stored reference for ``corpus/files/clean.xlsx`` must be recomputable, must point at
the exact workbook bytes it describes, must record the tool versions, and must not claim
a LibreOffice recalculation that never ran on this machine.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path, PureWindowsPath
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
REFERENCE = ROOT / "corpus" / "reference"


def _builder() -> Any:
    spec = importlib.util.spec_from_file_location(
        "build_reference", REFERENCE / "build_reference.py"
    )
    assert spec
    assert spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _stored() -> dict:
    return json.loads((REFERENCE / "clean.expected.json").read_text(encoding="utf-8"))


def test_p21_35_stored_reference_matches_a_fresh_computation() -> None:
    stored = _stored()
    fresh = _builder().compute()
    assert {k: v for k, v in stored.items() if k != "tool_versions"} == {
        k: v for k, v in fresh.items() if k != "tool_versions"
    }


def test_p21_35_reference_names_the_source_bytes_it_describes() -> None:
    stored = _stored()
    source = ROOT / stored["source"]
    assert hashlib.sha256(source.read_bytes()).hexdigest() == stored["source_sha256"]


def test_p21_35_reference_records_tool_versions_and_method() -> None:
    stored = _stored()
    versions = stored["tool_versions"]
    assert versions["python"]
    assert versions["openpyxl"]
    assert stored["method"].strip()
    # The external check is named and honestly marked as not run.
    assert versions["libreoffice"]["status"] == "لم يُختبر"
    assert "soffice" in versions["libreoffice"]["command"]


def test_p21_35_formulas_are_the_real_ones_from_the_workbook() -> None:
    stored = _stored()
    assert [row["formula_in_source"] for row in stored["rows"]] == ["=B2*C2", "=B3*C3", "=B4*C4"]
    assert stored["grand_total"] == "66.00"


def test_p21_35_the_source_path_is_the_same_on_every_platform(monkeypatch) -> None:
    r"""المسار المخزَّن بشرطات قدامية على كل نظام.

    `str(Path)` على ويندوز بيكتب `corpus\files\clean.xlsx`، والمرجع المخزَّن فيه
    `corpus/files/clean.xlsx`، فالمقارنة كانت بتفشل على ويندوز من غير ما يكون فيه
    رقم غلط. الاختبار بيحاكي ويندوز على لينكس.
    """
    module = _builder()
    real_relative = Path.relative_to

    def as_windows(path: Path, other: Path) -> PureWindowsPath:
        return PureWindowsPath(real_relative(path, other))

    monkeypatch.setattr(Path, "relative_to", as_windows)
    fresh = module.compute()
    monkeypatch.undo()
    assert "\\" not in fresh["source"]
    assert fresh["source"] == _stored()["source"]
