"""نسخة PyInstaller مصدر واحد للحقيقة: المتطلبات والوركفلو ودليل البناء.

نسختين مختلفتين في نفس الشجرة معناها إن اللي بيبني بياخد نسخة غير اللي اتجرّبت.
الاختبار ده بيقفل الباب ده: النسخة اللي `packaging/requirements-win-build.txt`
بيثبّتها هي اللي في كل مكان تاني.
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REQUIREMENTS = ROOT / "packaging" / "requirements-win-build.txt"
WORKFLOWS = ROOT / ".github" / "workflows"
README = ROOT / "README-BUILD.md"
PATTERN = re.compile(r"pyinstaller==([\d.]+)", re.IGNORECASE)


def _pinned_version() -> str:
    """The version the build requirements pin, which is the one that counts."""
    found = PATTERN.findall(REQUIREMENTS.read_text(encoding="utf-8"))
    assert found, "packaging/requirements-win-build.txt pins no PyInstaller version"
    assert len(set(found)) == 1, f"the requirements pin two versions: {sorted(set(found))}"
    return found[0]


def test_every_workflow_installs_the_pinned_version() -> None:
    """كل خطوة بتثبّت PyInstaller في أي وركفلو بتستخدم النسخة المثبّتة."""
    pinned = _pinned_version()
    wrong: list[str] = []
    for path in sorted(WORKFLOWS.glob("*.yml")):
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            for version in PATTERN.findall(line):
                if version != pinned:
                    wrong.append(f"{path.name}:{number} asks for {version}")

    assert not wrong, f"the pinned version is {pinned}: {wrong}"


def test_the_build_guide_installs_the_pinned_version() -> None:
    """الدليل اللي الناس بتقراه بيقول نفس النسخة."""
    pinned = _pinned_version()
    versions = set(PATTERN.findall(README.read_text(encoding="utf-8")))

    assert versions == {pinned}, f"README-BUILD.md says {sorted(versions)}, the pin is {pinned}"
