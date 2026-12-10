"""The jurisdiction folders are the contract the README states, and nothing else (A5-02).

`rules/jurisdictions/README.md` says a jurisdiction is a two-letter ISO 3166-1
code in upper case and a `SOURCES.md` that starts empty and is only filled with
documents that were downloaded and hashed. This test reads the folder the way a
loader would and refuses the shapes the README refuses, so the structure cannot
drift into something the contract does not describe.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
JURISDICTIONS = ROOT / "rules" / "jurisdictions"
COUNTRY_CODE = re.compile(r"^[A-Z]{2}$")
SOURCES = "SOURCES.md"


def jurisdiction_folders(root: Path = JURISDICTIONS) -> list[Path]:
    """The jurisdiction folders under `root`, refusing a code that is not ISO."""
    folders = sorted(path for path in root.iterdir() if path.is_dir())
    wrong = [path.name for path in folders if COUNTRY_CODE.match(path.name) is None]
    if wrong:
        raise ValueError(f"مجلدات ليست رمز دولة ISO 3166-1 بحرفين كبيرين: {wrong}")
    return folders


def sources_file(folder: Path) -> Path:
    """The registry a jurisdiction folder must hold, or a refusal that names it."""
    path = folder / SOURCES
    if not path.is_file():
        raise FileNotFoundError(f"الولاية {folder.name} بلا {SOURCES}")
    if path.stat().st_size == 0:
        raise ValueError(f"الولاية {folder.name}: {SOURCES} فاضي تمامًا")
    return path


def test_the_readme_states_the_contract() -> None:
    """The folder's own rules are written down before any jurisdiction is added."""
    readme = JURISDICTIONS / "README.md"
    assert readme.is_file(), "rules/jurisdictions/README.md مش موجود"
    text = readme.read_text(encoding="utf-8")
    for phrase in ("ISO 3166-1", SOURCES, "لم يُتحقق", "SHA-256"):
        assert phrase in text, f"README ما بيذكرش {phrase}"


def test_every_folder_is_a_country_code_and_holds_its_registry() -> None:
    """Each jurisdiction is `<ISO code>/SOURCES.md` with content in it."""
    folders = jurisdiction_folders()
    assert folders != [], "مافيش ولا ولاية في rules/jurisdictions"
    for folder in folders:
        assert sources_file(folder).read_text(encoding="utf-8").strip() != "", (
            f"{folder.name}: {SOURCES} فيه مسافات بس"
        )


def test_the_named_jurisdiction_is_egypt() -> None:
    """The jurisdiction Mohamed named is the one on disk, and it is not empty."""
    egypt = JURISDICTIONS / "EG" / SOURCES
    assert egypt.is_file(), "مجلد EG مش موجود"
    text = egypt.read_text(encoding="utf-8")
    assert "مصر" in text, "سجل EG ما بيقولش إنه لمصر"
    assert re.search(r"`docs/sources/[^`]+`", text), "سجل EG بلا ملف محلي واحد"


def test_a_folder_without_its_registry_is_refused(tmp_path: Path) -> None:
    """A jurisdiction added without SOURCES.md fails, and the message names it."""
    (tmp_path / "SA").mkdir()
    assert jurisdiction_folders(tmp_path) == [tmp_path / "SA"]
    with pytest.raises(FileNotFoundError, match="SA"):
        sources_file(tmp_path / "SA")


def test_a_lowercase_code_is_refused(tmp_path: Path) -> None:
    """`eg` is not `EG`: the README names the ISO form, so the loader checks it."""
    (tmp_path / "eg").mkdir()
    (tmp_path / "eg" / SOURCES).write_text("# سجل\n", encoding="utf-8")
    with pytest.raises(ValueError, match="eg"):
        jurisdiction_folders(tmp_path)
