"""الوركفلو اللي بيشغّل الـspec لازم ياخد الـOCR معاه.

`packaging/omnianalyzer.spec` بيوقف البناء لو `vendor/tesseract` ناقص، لأن مثبّت
بيوعد بـOCR وبيرد «مش متاح» أسوأ من مفيش بناء. وده اللي حصل فعلًا: فرع تاني في
`build-windows.yml` كان بيشغّل الـspec من غير الـvendor، فكان بيرفض.

الاختبار ده بيمنع التفرّع تاني: أي وركفلو بيدعو `omnianalyzer.spec` لازم يكون
بياخد خطوة الـvendor (أو `OMNI_ALLOW_NO_OCR` لبناء مش مثبّت)، والأكشن نفسه
لازم يسأل `ocr_bundle.problems` بدل ما يكرّر الشروط بإيده.

وفيه كمان حارس على بوابات الـUI: `check_ui_gate_lists.py` كان شغال في
`windows.yml` بس، فـ٢٦ ملف UI كانوا بيتخطّوا بصمت. لازم يبقى في `pr-checks.yml`.
"""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github" / "workflows"
ACTION = ROOT / ".github" / "actions" / "vendor-ocr" / "action.yml"
SPEC = "omnianalyzer.spec"


def _workflows_calling_the_spec() -> list[Path]:
    return [
        path for path in sorted(WORKFLOWS.glob("*.yml")) if SPEC in path.read_text(encoding="utf-8")
    ]


def test_every_workflow_building_the_spec_vendors_the_ocr_engine() -> None:
    """أي وركفلو بيشغّل الـspec بياخد tesseract معاه، مش بيسيبه يرفض."""
    callers = _workflows_calling_the_spec()
    assert callers, f"no workflow mentions {SPEC}; the guard has nothing to check"
    markers = ("vendor-ocr", "vendor/tesseract", "OMNI_ALLOW_NO_OCR")
    missing = [
        path.name
        for path in callers
        if not any(marker in path.read_text(encoding="utf-8") for marker in markers)
    ]
    assert not missing, (
        "these workflows run the spec without the OCR vendor step or the opt-out, "
        "so the build stops: " + ", ".join(missing)
    )


def test_the_vendor_action_asks_the_tree_own_predicate() -> None:
    """الأكشن بيسأل `ocr_bundle.problems` نفسه، مش نسخة تانية من الشروط."""
    assert ACTION.is_file(), ".github/actions/vendor-ocr/action.yml is gone"
    body = ACTION.read_text(encoding="utf-8")
    assert "ocr_bundle" in body, "the vendor action no longer asks ocr_bundle"
    assert "problems" in body, "the vendor action no longer asks ocr_bundle.problems"
    for required in ("ara.traineddata", "eng.traineddata", "osd.traineddata"):
        assert required in body, f"the vendor action no longer checks {required}"


def test_the_ui_gate_lists_are_checked_on_every_push() -> None:
    """بوابات الـUI بتتفحص في `pr-checks.yml`، مش في رن ويندوز بس."""
    checks = WORKFLOWS / "pr-checks.yml"
    body = checks.read_text(encoding="utf-8")
    assert "check_ui_gate_lists.py" in body, (
        "pr-checks.yml does not run scripts/check_ui_gate_lists.py, so a UI test file "
        "with no gate is only caught by a manual Windows run"
    )


def test_every_check_script_runs_in_a_workflow() -> None:
    """كل `scripts/check_*.py` بيتشغّل في وركفلو، أو مكتوب صراحة إنه مش بيتشغّل.

    البوابات اللي عايشة في سكربت ومحدش بينادي عليه بتفضل خضراء وهي مش بتقيس
    حاجة: `check_ui_gate_lists.py` قعد في `windows.yml` بس، و`check_baseline.py`
    كمان، والاتنين ماكانوش بيشوفوا الشغل اليومي.
    """
    scripts = sorted((ROOT / "scripts").glob("check_*.py"))
    assert scripts, "no scripts/check_*.py to guard"
    bodies = {
        path.name: path.read_text(encoding="utf-8") for path in sorted(WORKFLOWS.glob("*.yml"))
    }
    missing = [
        script.name
        for script in scripts
        if not any(script.name in body for body in bodies.values())
    ]
    assert not missing, (
        "these check scripts are in no workflow, so nothing runs them: " + ", ".join(missing)
    )
