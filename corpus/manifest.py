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

REQUIRED = ("name", "path", "bytes", "sha256", "type", "source", "license", "labels", "split")
TYPES = {"synthetic", "real"}
SPLITS = ("train", "dev", "test")
ANONYMISATION_DOC = "docs/anonymization.md"

# القاعدة الوحيدة للتقسيم: بايتات أول ٨ حروف من البصمة % 100.
# 0-69 → train، 70-84 → dev، 85-99 → test. مفيش قائمة تُحفظ ولا عشوائية،
# فإعادة التقسيم على أي جهاز بتطلع نفس النتيجة، وملف جديد بيتحط في مكانه لوحده.
SPLIT_RULE = "int(sha256[:8], 16) % 100 → 0-69 train، 70-84 dev، 85-99 test"
_SPLIT_EDGES = ((70, "train"), (85, "dev"), (100, "test"))


def split_of(sha256: str) -> str:
    """The split of a file, decided only by its hash."""
    bucket = int(str(sha256)[:8], 16) % 100
    for edge, name in _SPLIT_EDGES:
        if bucket < edge:
            return name
    raise ValueError("bucket خارج المدى")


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
        expected = split_of(str(entry.get("sha256", "")))
        if entry.get("split") != expected:
            problems.append(
                f"{where}: التقسيم المسجّل {entry.get('split')!r} مش مطابق للقاعدة ({expected}) — التقسيم مقفول بالهاش"
            )
        if entry.get("type") == "real":
            # ملف حقيقي ما يدخلش الريبو العام إلا بإخفاء هوية موثّق ومتحقَّق.
            if entry.get("anonymised") is not True:
                problems.append(
                    f"{where}: ملف حقيقي لازم يكون معاه anonymised: true (docs/anonymization.md)"
                )
            record = entry.get("anonymisation")
            if not isinstance(record, dict) or record.get("procedure") != ANONYMISATION_DOC:
                problems.append(
                    f"{where}: ملف حقيقي لازم يشاور على إجراء إخفاء الهوية {ANONYMISATION_DOC}"
                )
            elif record.get("re_detect_findings") != 0:
                problems.append(
                    f"{where}: ملف حقيقي لازم يكون re_detect_findings = 0 بعد الإخفاء (المقيس: {record.get('re_detect_findings')!r})"
                )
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
    on_disk = {
        path.relative_to(Path(root)) for path in sorted(files_dir.rglob("*")) if path.is_file()
    }
    for stray in sorted(on_disk - listed):
        problems.append(f"ملف في corpus/files/ مش في المانيفست: {stray}")
    return problems


def assert_not_test(name: str, manifest_path: Path = MANIFEST) -> None:
    """Refuse to touch a file from the test split while tuning anything.

    البند بيمنع الضبط على الـtest split. أي كود بيظبّط منطق لازم يعدّي من هنا الأول.
    """
    for entry in load(manifest_path).get("files", []):
        if entry.get("name") == name:
            if entry.get("split") == "test":
                raise AssertionError(f"{name} في الـtest split: ممنوع الضبط عليه")
            return
    raise KeyError(f"{name} مش في المانيفست")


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
