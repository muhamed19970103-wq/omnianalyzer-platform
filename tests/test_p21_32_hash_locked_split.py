"""P21-32: the train/dev/test split is locked by hash, and nothing is tuned on test.

The rule lives in ``corpus/manifest.py`` and the assignment is recorded per file in
``corpus/manifest.json``. Both are checked here: the recorded split must equal what the
rule computes, the rule must not move, and the guard that tuning code has to pass must
refuse a test-split file.
"""

from __future__ import annotations

import importlib.util
import json
import shutil
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[1]
CORPUS = ROOT / "corpus"


def _manifest() -> Any:
    spec = importlib.util.spec_from_file_location("corpus_manifest_split", CORPUS / "manifest.py")
    assert spec
    assert spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_p21_32_recorded_split_matches_the_hash_rule() -> None:
    module = _manifest()
    data = json.loads((CORPUS / "manifest.json").read_text(encoding="utf-8"))
    for entry in data["files"]:
        assert entry["split"] == module.split_of(entry["sha256"]), entry["name"]
        assert entry["split"] in module.SPLITS


def test_p21_32_split_rule_does_not_move() -> None:
    """Golden values: if the rule changes, every recorded split silently changes with it."""
    module = _manifest()
    assert module.split_of("0" * 64) == "train"  # bucket 0
    assert module.split_of("f" * 64) == "test"  # bucket 95
    assert module.split_of("a1b2c3d4" + "0" * 56) == "train"  # bucket 16


def test_p21_32_tuning_guard_refuses_the_test_split() -> None:
    module = _manifest()
    data = json.loads((CORPUS / "manifest.json").read_text(encoding="utf-8"))
    by_split = {entry["split"]: entry["name"] for entry in data["files"]}
    assert "test" in by_split
    assert "train" in by_split
    with pytest.raises(AssertionError):
        module.assert_not_test(by_split["test"])
    module.assert_not_test(by_split["train"])  # لا يرفع


def test_p21_32_manifest_check_reports_a_wrong_split(tmp_path: Path) -> None:
    module = _manifest()
    root = tmp_path / "repo"
    shutil.copytree(CORPUS, root / "corpus")
    path = root / "corpus" / "manifest.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["files"][0]["split"] = "test" if data["files"][0]["split"] != "test" else "train"
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    problems = module.check(path, root)
    assert any("مقفول بالهاش" in problem for problem in problems)
