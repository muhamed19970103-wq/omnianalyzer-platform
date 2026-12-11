"""Every data file the package reads has to travel inside the packaged app.

The first Windows build that got past its imports died on
``No such file: _internal/omni/branding/strings/ar.json``: the interface reads
its words from a data directory at import time, and the build recipe never
copied that directory. This test compares the two lists, so the next data
directory added to the package cannot be forgotten the same way.
"""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "src" / "omni"
SPEC = (ROOT / "packaging" / "omnianalyzer.spec").read_text(encoding="utf-8")

#: Files that are not data: the interpreter's own, and the marker that tells a
#: type checker the package carries its types inline.
IGNORED_SUFFIXES = {".py", ".pyc", ".pyi"}


def _data_destinations() -> set[str]:
    """The destination folders the build recipe copies data into."""
    found: set[str] = set()
    for line in SPEC.splitlines():
        if '"omni/' not in line:
            continue
        for piece in line.split('"'):
            if piece.startswith("omni/"):
                found.add(piece)
    return found


def _data_directories() -> set[str]:
    """Where the package keeps files that are not code, as build destinations."""
    found: set[str] = set()
    for path in PACKAGE.rglob("*"):
        if not path.is_file() or "__pycache__" in path.parts:
            continue
        if path.suffix in IGNORED_SUFFIXES:
            continue
        relative = path.parent.relative_to(PACKAGE)
        if not relative.parts:
            continue  # a marker at the package root, not a directory of data
        found.add("omni/" + relative.as_posix())
    return found


def test_every_data_directory_is_copied_into_the_build() -> None:
    missing = _data_directories() - _data_destinations()
    assert missing == set(), f"data directories the build never copies: {sorted(missing)}"


def test_the_catalog_files_are_named_explicitly() -> None:
    """The one that broke is named here, so a refactor cannot drop it quietly."""
    assert "omni/branding/strings" in _data_destinations()
    for locale in ("ar", "en"):
        assert (PACKAGE / "branding" / "strings" / f"{locale}.json").is_file()


def test_the_trusted_keys_travel_with_the_build_when_they_exist() -> None:
    """مفاتيح الترخيص: لو موجودة في الشجرة، الـspec بيحزمها مع الموديول.

    `load_trusted_keys` بيقرا `omni/commercial/trusted_keys` جنب الموديول، والملف
    ده مدخل من المالك. النسخة المبنية من غيره بترجع لمجلد الحالة أو البيئة —
    وده يعني إن حد على الجهاز يقدر يحدد مين يوقّع الترخيص.
    """
    spec = Path(__file__).resolve().parents[1] / "packaging" / "omnianalyzer.spec"
    text = spec.read_text(encoding="utf-8")

    assert "omni/commercial/trusted_keys" in text, (
        "the spec does not name the trusted-keys folder, so a build would carry no key"
    )
