"""The shipped program has to start on a machine that has only what we install.

The Windows build proved the hard way what a module-level import of an optional
library costs: PyInstaller froze an exe whose ``omni.extract`` needed OpenCV, and
the user got an English "Unhandled exception in script" dialog instead of a
window. These tests import every module of the package in a clean process, twice:
once with everything installed, and once with the heavy optional libraries
blocked, which is the state a plain ``pip install omnianalyzer`` is in.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

PACKAGE = Path(__file__).resolve().parents[1] / "src" / "omni"

#: Libraries a build may ship without. Blocking them proves the startup path
#: does not need them; a module that does need one must say so itself.
OPTIONAL_LIBRARIES = ("cv2", "paddleocr", "paddlepaddle", "onnxruntime")

_IMPORT_EVERYTHING = """
import importlib, json, sys
blocked = {blocked!r}
for name in blocked:
    sys.modules[name] = None
failures = {{}}
for name in json.load(open({names!r}, encoding="utf-8")):
    try:
        importlib.import_module(name)
    except BaseException as error:
        failures[name] = f"{{type(error).__name__}}: {{error}}"
print(json.dumps(failures))
"""


def _module_names() -> list[str]:
    names = ["omni"]
    for path in sorted(PACKAGE.rglob("*.py")):
        relative = path.relative_to(PACKAGE.parent).with_suffix("")
        parts = list(relative.parts)
        if parts[-1] == "__init__":
            parts.pop()
        names.append(".".join(parts))
    return names


def _import_all(tmp_path: Path, blocked: tuple[str, ...]) -> dict[str, str]:
    names = tmp_path / "names.json"
    names.write_text(json.dumps(_module_names()), encoding="utf-8")
    code = _IMPORT_EVERYTHING.format(blocked=blocked, names=str(names))
    # The source tree has to win: without PYTHONPATH this imported whatever
    # ``omni`` was installed in the interpreter's environment, so a module added
    # to this tree was reported missing by a test that never looked at it.
    environment = {**os.environ, "PYTHONPATH": str(PACKAGE.parent)}
    finished = subprocess.run(  # noqa: S603 - our own interpreter, a script we build here
        [sys.executable, "-c", code],
        check=False,
        capture_output=True,
        text=True,
        timeout=600,
        cwd=str(PACKAGE.parents[1]),
        env=environment,
    )
    assert finished.returncode == 0, f"the import process itself failed: {finished.stderr[-2000:]}"
    failures: dict[str, str] = json.loads(finished.stdout.strip().splitlines()[-1])
    return failures


def test_every_module_imports_in_a_clean_process(tmp_path: Path) -> None:
    """Nothing in the package may raise on import, with the full install present."""
    failures = _import_all(tmp_path, blocked=())
    assert failures == {}


def test_every_module_imports_without_the_optional_libraries(tmp_path: Path) -> None:
    """The same import, on a machine that has none of the heavy optional parts."""
    failures = _import_all(tmp_path, blocked=OPTIONAL_LIBRARIES)
    assert failures == {}


def test_ocr_says_what_is_missing_instead_of_crashing() -> None:
    """Without OpenCV the OCR path refuses in Arabic and the app still starts."""
    code = """
import json, sys
sys.modules["cv2"] = None
import omni.desktop  # noqa: F401 - the startup path has to survive
from omni.extract.ocr import OCR_UNAVAILABLE, OcrError, cv2_available, engine_info, preprocess
report = {"available": cv2_available(), "engine": engine_info()["opencv"]}
try:
    preprocess(b"not an image")
except OcrError as error:
    report["message"] = str(error)
    report["code"] = error.code
print(json.dumps(report, ensure_ascii=False))
"""
    finished = subprocess.run(  # noqa: S603 - our own interpreter, a script we build here
        [sys.executable, "-c", code],
        check=False,
        capture_output=True,
        text=True,
        timeout=300,
        cwd=str(PACKAGE.parents[1]),
    )
    assert finished.returncode == 0, finished.stderr[-2000:]
    report = json.loads(finished.stdout.strip().splitlines()[-1])
    assert report["available"] is False
    assert report["engine"] is False
    assert report["code"] == "OMNI-EXT-030"
    assert "OCR" in report["message"]
    assert "OpenCV" in report["message"]


def test_opencv_is_a_dependency_the_program_ships_with() -> None:
    """It is not optional: the exe is built from the same dependency list."""
    pyproject = (PACKAGE.parents[1] / "pyproject.toml").read_text(encoding="utf-8")
    core = pyproject.split("[project.optional-dependencies]", maxsplit=1)[0]
    assert "opencv-python-headless" in core


@pytest.mark.parametrize("name", ["omni.desktop", "omni.extract", "omni.extract.ocr"])
def test_the_startup_path_names(name: str) -> None:
    """A named module list, so a rename cannot quietly shrink the sweep above."""
    assert name in _module_names()
