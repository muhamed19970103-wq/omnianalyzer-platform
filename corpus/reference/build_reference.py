"""Build the reference outputs for the corpus, together with how they were made.

A reference output is a stored expected value set for a corpus file, so a later change
can be compared against something that was not produced by the code under test.

What this module can and cannot do here, stated plainly:

- **It computes the expected values itself**, with Python's ``decimal``, from the cells
  of the committed workbook. That is a second implementation, not an external tool.
- **LibreOffice recalculation is the external reference the addendum names, and it is
  not available on this machine.** So that part is recorded as «لم يُختبر» with the exact
  command that would produce it, and no value in the file pretends to come from it.

Every file it writes records: the source workbook and its SHA-256, the method, and the
tool versions used.

    python corpus/reference/build_reference.py           # rebuild and write
    python corpus/reference/build_reference.py --check   # compare with what is stored
"""

from __future__ import annotations

import hashlib
import json
import platform
import sys
from decimal import Decimal
from pathlib import Path

HERE = Path(__file__).resolve().parent
CORPUS = HERE.parent
SOURCE = CORPUS / "files" / "clean.xlsx"
TARGET = HERE / "clean.expected.json"

# The command that would produce the external reference. Written out because it was
# not run here: there is no LibreOffice on this machine.
LIBREOFFICE_COMMAND = (
    "soffice --headless --convert-to xlsx --outdir corpus/reference corpus/files/clean.xlsx"
)


def tool_versions() -> dict:
    import openpyxl

    return {
        "python": platform.python_version(),
        "openpyxl": openpyxl.__version__,
        "platform": platform.platform(),
        "libreoffice": {
            "status": "لم يُختبر",
            "reason": "LibreOffice مش مثبّت على الجهاز اللي اتبنى فيه الملف ده",
            "command": LIBREOFFICE_COMMAND,
        },
    }


def compute(path: Path = SOURCE) -> dict:
    """Expected totals, computed here with Decimal from the workbook's own cells."""
    import openpyxl

    sheet = openpyxl.load_workbook(path, data_only=False).active
    rows = list(sheet.iter_rows(values_only=True))
    expected: list[dict] = []
    grand = Decimal("0")
    for row in rows[1:]:
        if row[0] is None:
            continue
        qty = Decimal(str(row[1]))
        price = Decimal(str(row[2]))
        total = (qty * price).quantize(Decimal("0.01"))
        grand += total
        expected.append(
            {
                "region": row[0],
                "qty": str(qty),
                "price": str(price),
                "total": str(total),
                # الصيغة الحقيقية من الخلية نفسها، مش معاد بناؤها من أسماء الأعمدة.
                "formula_in_source": row[3]
                if isinstance(row[3], str) and row[3].startswith("=")
                else None,
            }
        )
    return {
        # Forward slashes on every platform: `str(Path)` writes `corpus\files\clean.xlsx`
        # on Windows, and the stored reference is compared to a fresh computation there.
        "source": path.relative_to(CORPUS.parent).as_posix(),
        "source_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "method": "Decimal من خلايا الـworkbook مباشرة (openpyxl, data_only=False)؛ الصيغة الأصلية مسجّلة في formula_in_source",
        "independent_of": "محرك الاستيراد في omni — الأرقام دي محسوبة هنا من الصفر",
        "tool_versions": tool_versions(),
        "rows": expected,
        "grand_total": str(grand.quantize(Decimal("0.01"))),
    }


def main(argv: list[str]) -> int:
    fresh = compute()
    if "--check" in argv:
        if not TARGET.exists():
            sys.stdout.write("الملف المرجعي مش موجود\n")
            return 1
        stored = json.loads(TARGET.read_text(encoding="utf-8"))
        same = {k: v for k, v in stored.items() if k != "tool_versions"} == {
            k: v for k, v in fresh.items() if k != "tool_versions"
        }
        sys.stdout.write("مطابق\n" if same else "مختلف عن المرجع المخزَّن\n")
        return 0 if same else 1
    TARGET.write_text(json.dumps(fresh, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    sys.stdout.write(f"wrote {TARGET.relative_to(CORPUS.parent)} ({len(fresh['rows'])} صف)\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
