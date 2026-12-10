"""حارس الانحدار: مفيش ملف اختفى من `72666eb5` من غير حكم مكتوب.

الدمج اللي ضيّع موزّع العامل ضيّع معاه الاختبارات اللي كانت بتحرسه، فالسويت فضلت
خضرا. مفيش اختبار بيمسك انحدار اختباره اتشال معاه — إلا اختبار بيقرا قايمة
باللي كان موجود. ده هو.
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "docs" / "removed-since-72666eb5.md"

#: كل ملف كان في `72666eb5` ومش في هذه الشجرة، من مخرَج `diff -rq`.
REMOVED_SINCE_72666EB5: tuple[str, ...] = (
    ".coverage",
    "packaging/BUNDLED-OCR.md",
    "packaging/FROZEN-WORKER.md",
    "packaging/ocr_bundle.py",
    "rust/omni_dedup/target",
    "src/omni/ui/views/connections.py",
    "src/omni/ui/views/license.py",
    "src/omni/ui/widgets/connections.py",
    "src/omni/ui/widgets/license.py",
    "tests/test_bundled_ocr.py",
    "tests/test_ocr_bundle.py",
    "tests/test_ocr_check.py",
    "tests/test_parser_worker_dispatch.py",
    "tests/test_plugin_worker_dispatch.py",
    "tests/test_ui_connections.py",
    "tests/test_ui_license.py",
    "tests/test_worker_stdio_contract.py",
)

#: `pending-restore` is deliberately absent: a file that is still waiting for its
#: original is an open gap, and an open gap must fail this test, not be a verdict.
VERDICTS = {"restored", "intentional", "lost-original"}


def _rows() -> dict[str, tuple[str, str, str]]:
    """The manifest as ``path -> (verdict, reason, covered_by)``."""
    found: dict[str, tuple[str, str, str]] = {}
    for line in MANIFEST.read_text(encoding="utf-8").splitlines():
        if not line.startswith("| `"):
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if len(cells) < 4:
            continue
        path = cells[0].strip("`")
        found[path] = (cells[1], cells[2], cells[3])
    return found


def _covered_by_files(cell: str) -> list[str]:
    """The test files a `lost-original` row says cover the contract it carried."""
    return [piece.strip().strip("`").strip() for piece in re.findall(r"`[^`]+`", cell)]


def test_every_file_removed_since_the_working_build_has_a_verdict() -> None:
    """أي ملف ناقص من غير سطر في القايمة = فشل."""
    listed = _rows()
    unaccounted = [path for path in REMOVED_SINCE_72666EB5 if path not in listed]
    extra = [path for path in listed if path not in REMOVED_SINCE_72666EB5]

    assert not unaccounted, f"removed with no verdict: {unaccounted}"
    assert not extra, f"the manifest lists files that were never in 72666eb5: {extra}"


def test_every_verdict_is_known_and_has_a_reason() -> None:
    """الحكم من المجموعة المعروفة، ومعه سبب مكتوب، ومفيش `pending-restore`."""
    rows = _rows()
    pending = [path for path, (verdict, _r, _c) in rows.items() if verdict == "pending-restore"]
    assert not pending, f"still waiting for an original, which is an open gap: {pending}"
    for path, (verdict, reason, _covered) in rows.items():
        assert verdict in VERDICTS, f"{path}: unknown verdict {verdict!r}"
        assert len(reason.strip()) > 10, f"{path}: no reason written"


def test_a_lost_original_is_covered_by_a_test_that_exists() -> None:
    """الأصل مش في الأرشيف: لازم ملف اختبار جديد موجود بيغطي نفس العقد."""
    rows = _rows()
    uncovered = [
        path
        for path, (verdict, _reason, covered) in rows.items()
        if verdict == "lost-original" and not _covered_by_files(covered)
    ]
    assert not uncovered, f"lost with no replacement coverage: {uncovered}"
    for path, (verdict, _reason, covered) in rows.items():
        if verdict != "lost-original":
            continue
        for name in _covered_by_files(covered):
            assert (ROOT / name).exists(), (
                f"{path} claims coverage from a file that is not here: {name}"
            )


def test_a_restored_file_is_actually_back() -> None:
    """اللي حكمه `restored` لازم يكون موجود."""
    missing = [
        path
        for path, (verdict, _reason, _covered) in _rows().items()
        if verdict == "restored" and not (ROOT / path).exists()
    ]
    assert not missing, f"declared restored but absent: {missing}"


def test_an_intentional_removal_is_actually_gone_and_the_reason_says_why() -> None:
    """اللي حكمه `intentional` مش موجود فعلًا، ومش هيرجع بالغلط."""
    back = [
        path
        for path, (verdict, _reason, _covered) in _rows().items()
        if verdict == "intentional" and (ROOT / path).exists()
    ]
    assert not back, f"removed on purpose but present again: {back}"


def test_a_lost_original_that_somehow_came_back_is_reported() -> None:
    """لو الأصل ظهر تاني يومًا ما، القايمة لازم تتحدّث لـ`restored`."""
    stale = [
        path
        for path, (verdict, _reason, _covered) in _rows().items()
        if verdict == "lost-original" and (ROOT / path).exists()
    ]
    assert not stale, f"the original came back but the manifest still says lost: {stale}"


def test_the_build_recipe_names_every_worker_module() -> None:
    """كل موديول في `WORKERS` لازم يكون في `hiddenimports`، وإلا الـexe مالوش عامل."""
    from omni.core.frozen import WORKERS  # noqa: PLC0415 - the list under test

    spec = (ROOT / "packaging" / "omnianalyzer.spec").read_text(encoding="utf-8")
    named = set(re.findall(r'"([\w.]+)"', spec))
    missing = [module for module in WORKERS.values() if module not in named]

    assert not missing, f"worker modules the build would not carry: {missing}"


def test_the_build_refuses_to_ship_without_an_ocr_engine() -> None:
    """الفحص اللي بيمنع بناءً بلا محرك لازم يكون في الـspec، مش اتشال مع الحاجة اللي بيحميها."""
    spec = (ROOT / "packaging" / "omnianalyzer.spec").read_text(encoding="utf-8")

    assert "OCR_PROBLEMS = problems(ROOT)" in spec
    assert "raise SystemExit(" in spec
    assert 'datas.append((str(ROOT / VENDOR_FOLDER), "tesseract"))' in spec
