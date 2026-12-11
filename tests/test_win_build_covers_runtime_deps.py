"""قايمة بناء ويندوز لازم تحمل كل تبعية بيعلنها المشروع، وإلا الـexe بيبني ناقص.

`pyproject.toml` هو اللي بيقول إيه اللي البرنامج محتاجه وقت التشغيل،
و`packaging/requirements-win-build.txt` هو اللي بيتبني منه الـexe على ويندوز.
الفرق بينهم مش نظري: xlsxwriter كانت في الأول ومش في التاني، فزر «تصدير Excel»
بيرمي `ModuleNotFoundError` في النسخة اللي محمد بيسلمها، والـCI كان أخضر لأنه
بينفّذ `pip install -e .`.
"""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PYPROJECT = ROOT / "pyproject.toml"
WIN_BUILD = ROOT / "packaging" / "requirements-win-build.txt"

#: The one deliberate swap: the metapackage is replaced by the two parts the app loads.
SWAPPED = {"pyside6": {"pyside6-essentials", "shiboken6"}}


def _normalise(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name.strip().lower())


def _project_dependencies() -> set[str]:
    data = tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))
    names: set[str] = set()
    for entry in data["project"]["dependencies"]:
        name = re.split(r"[<>=!~\[; ]", entry.strip(), maxsplit=1)[0]
        names.add(_normalise(name))
    for entry in data["project"].get("optional-dependencies", {}).get("ui", []):
        name = re.split(r"[<>=!~\[; ]", entry.strip(), maxsplit=1)[0]
        names.add(_normalise(name))
    return names


def _win_build_packages() -> set[str]:
    names: set[str] = set()
    for line in WIN_BUILD.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        name = re.split(r"[<>=!~\[; ]", stripped, maxsplit=1)[0]
        names.add(_normalise(name))
    return names


def test_every_runtime_dependency_is_in_the_windows_build_list() -> None:
    """كل تبعية تشغيل في pyproject لازم تكون في قايمة البناء، أو بديلها المعلن."""
    wanted = _project_dependencies()
    have = _win_build_packages()
    missing = {
        name
        for name in wanted
        if name not in have and not (SWAPPED.get(name, set()) & have)
    }
    assert missing == set(), (
        "these runtime dependencies are declared in pyproject and absent from "
        f"packaging/requirements-win-build.txt: {sorted(missing)}"
    )


def test_the_build_installs_the_project_and_not_only_the_pinned_list() -> None:
    """السكربت لازم ينصّب المشروع نفسه، وإلا الـexe بيتبني من قايمة ناقصة."""
    script = (ROOT / "packaging" / "build-win.ps1").read_text(encoding="utf-8")
    assert re.search(r"pip install[^\n]*-e\s+\"\\.\"", script) or re.search(
        r"pip install[^\n]*-e\s+\"\.\"", script
    ), "build-win.ps1 does not install the project itself"
