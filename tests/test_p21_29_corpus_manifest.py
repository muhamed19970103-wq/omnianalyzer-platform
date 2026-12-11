"""P21-29: every corpus file has a manifest entry with source, license, hash, type, labels.

The manifest is the only record of what is in the corpus. These tests keep it true and
keep the committed bytes reproducible, so the recorded SHA-256 can be re-checked by
anyone who runs the generator.
"""

from __future__ import annotations

import importlib.util
import json
import shutil
import zipfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
CORPUS = ROOT / "corpus"


def _module(name: str, path: Path) -> Any:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec
    assert spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_p21_29_manifest_is_sound() -> None:
    manifest = _module("corpus_manifest", CORPUS / "manifest.py")
    assert manifest.check() == []


def test_p21_29_every_entry_carries_the_five_facts() -> None:
    data = json.loads((CORPUS / "manifest.json").read_text(encoding="utf-8"))
    assert data["files"], "المانيفست فاضي"
    for entry in data["files"]:
        assert entry["source"].strip()
        assert entry["license"].strip()
        assert len(entry["sha256"]) == 64
        assert entry["type"] in {"synthetic", "real"}
        assert entry["labels"]


def test_p21_29_committed_bytes_are_reproducible() -> None:
    """A recorded hash is only worth something if the generator gives it back."""
    generate = _module("corpus_generate", CORPUS / "generate.py")
    data = json.loads((CORPUS / "manifest.json").read_text(encoding="utf-8"))
    recorded = {entry["name"]: entry["sha256"] for entry in data["files"]}
    with __import__("tempfile").TemporaryDirectory() as scratch:
        fresh = generate.hashes(generate.build(Path(scratch)))
        seeds = sorted({entry["seed"] for entry in data["files"] if "seed" in entry})
        for seed in seeds:
            fresh |= generate.hashes(generate.build_seeded(seed, Path(scratch)))
    assert fresh == recorded


def test_p21_29_unlisted_file_is_reported(tmp_path: Path) -> None:
    manifest = _module("corpus_manifest_2", CORPUS / "manifest.py")
    root = tmp_path / "repo"
    shutil.copytree(CORPUS, root / "corpus")
    (root / "corpus" / "files" / "stray.csv").write_text("x\n", encoding="utf-8")
    problems = manifest.check(root / "corpus" / "manifest.json", root)
    assert any("مش في المانيفست" in problem for problem in problems)


def test_p21_29_tampered_hash_is_reported(tmp_path: Path) -> None:
    manifest = _module("corpus_manifest_3", CORPUS / "manifest.py")
    root = tmp_path / "repo"
    shutil.copytree(CORPUS, root / "corpus")
    path = root / "corpus" / "manifest.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["files"][0]["sha256"] = "0" * 64
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    problems = manifest.check(path, root)
    assert any("البصمة مختلفة" in problem for problem in problems)


def test_p21_29_the_bytes_do_not_depend_on_the_platform(tmp_path: Path, monkeypatch) -> None:
    """نفس الملف على ويندوز ولينكس: تسع بايتات في هيدر الـzip ما تفرقش البصمة.

    `zipfile` بياخد «version made by» من النظام: صفر على ويندوز، ٣ على غيره. المحتوى
    جوه الأرشيف واحد، والبصمة كانت بتختلف، فالمانيفست كان بيبان غلط على ويندوز.
    """
    generate = _module("corpus_generate_windows", CORPUS / "generate.py")
    data = json.loads((CORPUS / "manifest.json").read_text(encoding="utf-8"))
    recorded = {entry["name"]: entry["sha256"] for entry in data["files"]}
    seeds = sorted({entry["seed"] for entry in data["files"] if "seed" in entry})

    real_init = zipfile.ZipInfo.__init__

    def as_windows(info: zipfile.ZipInfo, *args: Any, **kwargs: Any) -> None:
        real_init(info, *args, **kwargs)
        info.create_system = 0

    monkeypatch.setattr(zipfile.ZipInfo, "__init__", as_windows)
    fresh = generate.hashes(generate.build(tmp_path / "windows"))
    for seed in seeds:
        fresh |= generate.hashes(generate.build_seeded(seed, tmp_path / "windows"))
    monkeypatch.undo()
    assert fresh == recorded
