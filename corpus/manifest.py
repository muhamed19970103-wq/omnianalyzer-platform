"""Validate ``corpus/manifest.json`` against the bytes in ``corpus/files/``.

The manifest is the only record of what is in the corpus: for every file its source,
its license, its SHA-256, whether it is synthetic or real, and its labels. This module
is the check that keeps the record true.

    python corpus/manifest.py      # exit 1 and print every problem it finds
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
MANIFEST = HERE / "manifest.json"

REQUIRED = ("name", "path", "bytes", "sha256", "type", "source", "license", "labels")
TYPES = {"synthetic", "real"}


def load(path: Path = MANIFEST) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def check(manifest_path: Path = MANIFEST, root: Path = ROOT) -> list[str]:
    """Return every problem with the manifest; an empty list means it is sound."""
    manifest = load(manifest_path)
    problems: list[str] = []
    entries = manifest.get("files")
    if not isinstance(entries, list) or not entries:
        return ["المانيفست ما فيهوش أي ملف"]

    seen: set[str] = set()
    listed: set[Path] = set()
    for index, entry in enumerate(entries, 1):
        where = f"صف {index} ({entry.get('name', '?')})"
        for key in REQUIRED:
            if key not in entry:
                problems.append(f"{where}: ناقص الحقل {key}")
        if entry.get("name") in seen:
            problems.append(f"{where}: الاسم مكرر")
        seen.add(entry.get("name", ""))
        if entry.get("type") not in TYPES:
            problems.append(f"{where}: النوع {entry.get('type')!r} مش واحد من {sorted(TYPES)}")
        labels = entry.get("labels")
        if not isinstance(labels, list) or not labels:
            problems.append(f"{where}: لازم labels غير فاضية")
        if entry.get("type") == "real" and entry.get("anonymised") is not True:
            problems.append(f"{where}: ملف حقيقي لازم يكون معاه anonymised: true (docs/anonymization.md)")
        if not str(entry.get("source", "")).strip():
            problems.append(f"{where}: المصدر فاضي")
        if not str(entry.get("license", "")).strip():
            problems.append(f"{where}: الترخيص فاضي")

        relative = Path(str(entry.get("path", "")))
        listed.add(relative)
        target = Path(root) / relative
        if not target.is_file():
            problems.append(f"{where}: الملف مش موجود: {relative}")
            continue
        data = target.read_bytes()
        digest = hashlib.sha256(data).hexdigest()
        if digest != entry.get("sha256"):
            problems.append(f"{where}: البصمة مختلفة عن الملف ({digest} != {entry.get('sha256')})")
        if len(data) != entry.get("bytes"):
            problems.append(f"{where}: الحجم مختلف ({len(data)} != {entry.get('bytes')})")

    files_dir = Path(root) / "corpus" / "files"
    on_disk = {path.relative_to(Path(root)) for path in sorted(files_dir.rglob("*")) if path.is_file()}
    for stray in sorted(on_disk - listed):
        problems.append(f"ملف في corpus/files/ مش في المانيفست: {stray}")
    return problems


def main() -> int:
    problems = check()
    for problem in problems:
        sys.stdout.write(problem + "\n")
    if problems:
        return 1
    sys.stdout.write(f"المانيفست سليم: {len(load()['files'])} ملف\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
