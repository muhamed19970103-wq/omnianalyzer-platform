"""P21-33: a real file enters the public repository only after documented anonymisation.

The manifest is the gate: a ``type: real`` entry without the anonymisation record is
refused, and the record must point at the documented procedure and report zero findings
after masking (the measurement ``docs/anonymization.md`` describes).
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import shutil
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
CORPUS = ROOT / "corpus"


def _manifest() -> Any:
    spec = importlib.util.spec_from_file_location("corpus_manifest_real", CORPUS / "manifest.py")
    assert spec
    assert spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _with_real_entry(tmp_path: Path, **fields: Any) -> tuple[object, Path, Path]:
    module = _manifest()
    root = tmp_path / "repo"
    shutil.copytree(CORPUS, root / "corpus")
    sample = root / "corpus" / "files" / "real_sample.xlsx"
    shutil.copy(root / "corpus" / "files" / "clean.xlsx", sample)
    path = root / "corpus" / "manifest.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    entry = {
        "name": "real_sample",
        "path": "corpus/files/real_sample.xlsx",
        "bytes": sample.stat().st_size,
        "sha256": hashlib.sha256(sample.read_bytes()).hexdigest(),
        "type": "real",
        "source": "ملف عميل (مثال)",
        "license": "private",
        "labels": ["real"],
        "split": module.split_of(hashlib.sha256(sample.read_bytes()).hexdigest()),
        **fields,
    }
    data["files"].append(entry)
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return module, path, root


def test_p21_33_real_file_without_anonymisation_is_refused(tmp_path: Path) -> None:
    module, path, root = _with_real_entry(tmp_path)
    problems = module.check(path, root)
    assert any("anonymised: true" in problem for problem in problems)


def test_p21_33_real_file_must_point_at_the_documented_procedure(tmp_path: Path) -> None:
    module, path, root = _with_real_entry(tmp_path, anonymised=True)
    problems = module.check(path, root)
    assert any("docs/anonymization.md" in problem for problem in problems)


def test_p21_33_real_file_with_findings_left_after_masking_is_refused(tmp_path: Path) -> None:
    module, path, root = _with_real_entry(
        tmp_path,
        anonymised=True,
        anonymisation={"procedure": "docs/anonymization.md", "re_detect_findings": 2},
    )
    problems = module.check(path, root)
    assert any("re_detect_findings" in problem for problem in problems)


def test_p21_33_real_file_with_a_full_record_passes(tmp_path: Path) -> None:
    module, path, root = _with_real_entry(
        tmp_path,
        anonymised=True,
        anonymisation={"procedure": "docs/anonymization.md", "re_detect_findings": 0},
    )
    assert module.check(path, root) == []
