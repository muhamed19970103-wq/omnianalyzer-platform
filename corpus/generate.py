"""Build the committed corpus files byte-for-byte, and keep the manifest honest.

The corpus files in ``corpus/files/`` are synthetic and generated here. The content
comes from ``tests/corpus_builder.py`` (the builder the ingestion tests already use);
this module adds the one thing the manifest needs: **byte-stable output**.

Why it is needed: openpyxl writes the current time into ``docProps/core.xml`` and into
the zip entry dates, so two builds of the same workbook differ byte for byte and a
recorded SHA-256 would never match again. Every archive is therefore rewritten with a
fixed timestamp, which makes ``sha256`` in ``corpus/manifest.json`` a claim you can
re-check by running this module.

Usage:
    python corpus/generate.py           # rebuild corpus/files/ and print the hashes
    python corpus/generate.py --check   # rebuild in a temp dir, compare with the manifest
"""

from __future__ import annotations

import hashlib
import re
import sys
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
FILES = HERE / "files"
BUILDER = HERE.parent / "tests"

# Fixed moment written into every archive, so the bytes never depend on the clock.
FIXED_STAMP = "2020-01-01T00:00:00Z"
FIXED_DATE_TIME = (2020, 1, 1, 0, 0, 0)

# The subset that needs no LibreOffice and no random encryption, so it can be committed.
# Left out on purpose: `locked.xlsx` (random encryption salt on every build), and
# `formulas_recalculated`/`legacy`/`ods` (they need LibreOffice). `formulas.xlsx` is also
# left out: the builder's clean workbook already carries formulas, so its bytes equal
# clean.xlsx and a second manifest entry would say nothing new.
KEEP = (
    "clean",
    "messy",
    "macro",
    "arabic_cp1256",
    "arabic_utf8_bom",
    "euro",
    "no_header",
    "side_by_side",
    "corrupt",
)

_CREATED = re.compile(rb"(<dcterms:created[^>]*>)[^<]*(</dcterms:created>)")
_MODIFIED = re.compile(rb"(<dcterms:modified[^>]*>)[^<]*(</dcterms:modified>)")


def _normalise_archive(path: Path) -> None:
    """Rewrite an OOXML archive with fixed timestamps, in place."""
    with zipfile.ZipFile(path) as source:
        entries = [(info.filename, source.read(info.filename)) for info in source.infolist()]
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as target:
        for name, data in entries:
            if name == "docProps/core.xml":
                stamp = FIXED_STAMP.encode()
                data = _CREATED.sub(rb"\g<1>" + stamp + rb"\g<2>", data)
                data = _MODIFIED.sub(rb"\g<1>" + stamp + rb"\g<2>", data)
            info = zipfile.ZipInfo(name, date_time=FIXED_DATE_TIME)
            info.compress_type = zipfile.ZIP_DEFLATED
            target.writestr(info, data)


def build(destination: Path = FILES) -> dict[str, Path]:
    """Write the committed corpus into ``destination`` and return name -> path."""
    if str(BUILDER) not in sys.path:
        sys.path.insert(0, str(BUILDER))
    import corpus_builder  # noqa: PLC0415 - the builder lives with the tests

    destination = Path(destination)
    destination.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as scratch:
        built = corpus_builder.build_corpus(Path(scratch))
        missing = [name for name in KEEP if name not in built]
        if missing:
            raise SystemExit(f"المولّد ما أنتجش: {missing}")
        written: dict[str, Path] = {}
        for name in KEEP:
            target = destination / built[name].name
            target.write_bytes(built[name].read_bytes())
            # corrupt.xlsx is a truncated archive by design: it is written below from the
            # normalised clean workbook, so it must not go through the zip rewrite.
            if target.suffix in {".xlsx", ".xlsm"} and name != "corrupt":
                _normalise_archive(target)
            written[name] = target
        # corrupt.xlsx must stay a truncated copy of the *normalised* clean workbook.
        written["corrupt"].write_bytes(written["clean"].read_bytes()[:600])
    return written


def hashes(paths: dict[str, Path]) -> dict[str, str]:
    """Hash every file, keyed by file stem - the same key ``manifest.json`` uses."""
    return {path.stem: hashlib.sha256(path.read_bytes()).hexdigest() for path in paths.values()}


def main(argv: list[str]) -> int:
    if "--check" in argv:
        import json

        manifest = json.loads((HERE / "manifest.json").read_text(encoding="utf-8"))
        recorded = {entry["name"]: entry["sha256"] for entry in manifest["files"]}
        with tempfile.TemporaryDirectory() as scratch:
            fresh = hashes(build(Path(scratch)))
        drift = {n: (recorded.get(n), h) for n, h in fresh.items() if recorded.get(n) != h}
        for name, (was, now) in drift.items():
            sys.stdout.write(f"drift {name}: {was} -> {now}\n")
        sys.stdout.write(f"{len(fresh) - len(drift)}/{len(fresh)} ملفات مطابقة للمانيفست\n")
        return 1 if drift else 0
    for name, digest in sorted(hashes(build()).items()):
        sys.stdout.write(f"{name} {digest}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
