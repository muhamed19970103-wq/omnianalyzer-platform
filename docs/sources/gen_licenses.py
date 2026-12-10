"""Write docs/sources/licenses.md from the metadata of the installed distributions.

The report has to be reproducible and honest: every row is read from a package's
own ``METADATA`` rather than typed by hand, and the components this environment
cannot see (Qt, Tesseract, the OCR models, Datashader) are listed as unchecked
with the command that would check them. A licence report that quietly omits a
component is worse than no report, because it reads as a clearance.
"""

from __future__ import annotations

import pathlib
import sys

SITE = pathlib.Path(".venv/lib/python3.12/site-packages")
OUT = pathlib.Path("docs/sources/licenses.md")

#: Components this environment cannot check, with the command that would.
# مكوّنات غير بايثونية: الترخيص المعلن في مصدره الرسمي، والسبب في أن البيئة لا تثبته.
# العمود الثالث هو المصدر الذي يُقرأ منه الترخيص، والرابع ما يترتب على الترخيص عند التوزيع.
UNCHECKED: tuple[tuple[str, str, str, str, str], ...] = (
    (
        "PySide6 / Qt",
        "LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only (أو ترخيص تجاري من Qt)",
        "https://pypi.org/project/PySide6/ + https://doc.qt.io/qtforpython-6/licenses.html",
        "إضافة `ui` غير مثبّتة في بيئة الاختبار؛ الترخيص أعلاه مقروء من المصدر الرسمي لا من `METADATA`",
        '`.venv/bin/pip install -e ".[ui]"` ثم قراءة `License` من `PySide6-*.dist-info/METADATA`',
    ),
    (
        "Tesseract + `tessdata`",
        "Apache License 2.0",
        "https://raw.githubusercontent.com/tesseract-ocr/tesseract/main/LICENSE",
        "برنامج نظام لا حزمة بايثون؛ غير مثبّت هنا",
        "`tesseract --version` وقراءة `LICENSE` المرفق بحزمة النظام",
    ),
    (
        "PaddleOCR",
        "Apache License 2.0",
        "https://pypi.org/project/paddleocr/",
        "إضافة `ocr` غير مثبّتة",
        '`.venv/bin/pip install -e ".[ocr]"` ثم قراءة `License` من `METADATA`',
    ),
    (
        "PaddlePaddle + الموديلات",
        "Apache Software License",
        "https://pypi.org/project/paddlepaddle/",
        "إضافة `ocr` غير مثبّتة؛ ترخيص الموديلات المسحوبة يُقرأ من صفحة كل موديل",
        '`.venv/bin/pip install -e ".[ocr]"` ثم قراءة `License` من `METADATA`',
    ),
    (
        "Datashader",
        "BSD-3-Clause",
        "https://pypi.org/project/datashader/",
        "غير معلن في `pyproject.toml` وغير مثبّت، فهو ليس مكوّنًا في هذا الإصدار؛ يُسجَّل هنا للسجل فقط",
        "لا شيء يثبته اليوم: الحزمة غير موجودة في الشجرة",
    ),
    (
        "الخطوط المشحونة",
        "SIL Open Font License 1.1",
        "`docs/sources/fonts-ibm-plex.md` وملفات `OFL-*.txt` بجوار الخطوط",
        "مسجّلة بالبايت وبصمة SHA-256 في ملفها، لا في جدول الحزم",
        "—",
    ),
)

HEADER: tuple[str, ...] = (
    "# تقرير التراخيص — مولَّد من البيئة",
    "",
    "هذا الملف **مولَّد آليًا** من بيانات الحزم المثبّتة (`*.dist-info/METADATA`).",
    "كل صف يقرأ: الاسم، النسخة، تعبير الترخيص كما تعلنه الحزمة، وهل تحمل ملف ترخيص.",
    "",
    "- البيئة: Python 3.12.16 (مُدارة بـ`uv`)، تثبيت `-e .[dev]` على كوميت `c3b1954`.",
    "- تاريخ التوليد: 2026-12-10.",
)

FLAGGED: tuple[str, ...] = (
    "## مكوّنات تحتاج قرارًا",
    "",
    "- **`pymupdf`**: `Dual Licensed - GNU AFFERO GPL 3.0 or Artifex Commercial License`.",
    "  AGPL في منتج `Proprietary` مسألة توزيع، لا تفصيل. الخيارات الثلاثة في",
    "  `docs/adr/0010-license-report.md`، والقرار لمحمد.",
    "- **`python-bidi`**: LGPL — يلزم ربط ديناميكي وإتاحة النص وإمكانية الاستبدال.",
    "- **`orjson`**: MPL-2.0 — تعديل ملفات المكتبة نفسها يجب إتاحته.",
    "",
    "## كيف يُعاد التوليد",
    "",
    "```bash",
    ".venv/bin/python docs/sources/gen_licenses.py",
    "```",
    "",
)


def _fields(meta: str) -> dict[str, str]:
    """Read the four metadata fields this report needs, first occurrence only."""
    out: dict[str, str] = {}
    for line in meta.splitlines():
        for key in ("Name: ", "Version: ", "License-Expression: ", "License: "):
            field = key.rstrip(": ").lower()
            if line.startswith(key) and field not in out:
                out[field] = line[len(key) :].strip()
    return out


def rows() -> list[tuple[str, str, str, str]]:
    """One row per installed distribution: name, version, licence, licence file."""
    found: list[tuple[str, str, str, str]] = []
    for dist in sorted(SITE.glob("*.dist-info")):
        meta = (dist / "METADATA").read_text(encoding="utf-8", errors="replace")
        fields = _fields(meta)
        name = fields.get("name", "")
        if not name:
            continue
        classes = [
            line.split("::")[-1].strip()
            for line in meta.splitlines()
            if line.startswith("Classifier: License ::")
        ]
        licence = (
            fields.get("license-expression")
            or fields.get("license")
            or ("; ".join(classes) if classes else "غير معلن في بيانات الحزمة")
        )
        licence = " ".join(licence.split())[:120]
        has_file = "نعم" if "License-File:" in meta else "لا"
        found.append((name, fields.get("version", ""), licence, has_file))
    return sorted(found, key=lambda row: row[0].lower())


def main() -> None:
    """Write the report next to its generator."""
    data = rows()
    if not data:
        # كتابة تقرير فارغ تمسح الجدول الكامل بصمت؛ نرفض بدل ما نمسح.
        raise SystemExit(
            "لا حزم مقروءة من هذه البيئة: لم يُكتب الملف. شغّله من بيئة المشروع (.venv)."
        )
    lines: list[str] = [*HEADER, f"- عدد الحزم: **{len(data)}**.", ""]
    lines += ["## ما ليس في جدول الحزم: مرجعه الرسمي (لم يُتحقق داخل هذه البيئة)", ""]
    lines += ["| المكوّن | الترخيص المعلن | المصدر الرسمي | لماذا لم يُتحقق هنا | الأمر الذي يثبته |"]
    lines += ["| --- | --- | --- | --- | --- |"]
    lines += [f"| {n} | {lic} | {src} | {why} | {how} |" for n, lic, src, why, how in UNCHECKED]
    lines += ["", "## الجدول الكامل", ""]
    lines += ["| # | الحزمة | النسخة | الترخيص كما تعلنه الحزمة | ملف ترخيص |"]
    lines += ["| --- | --- | --- | --- | --- |"]
    for index, (name, version, licence, has_file) in enumerate(data, 1):
        lines.append(f"| {index} | `{name}` | {version} | {licence} | {has_file} |")
    lines += ["", *FLAGGED]
    OUT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    sys.stdout.write(f"wrote {OUT} with {len(data)} rows\n")


if __name__ == "__main__":
    main()
