"""جذر الملفات في النسخة المبنية: `_internal` مش جنب الـexe.

في بناء PyInstaller بمجلد واحد الملفات في `_internal`، و`sys._MEIPASS` هو المجلد
ده. العدّ من `__file__` هناك بيوصل جنب الـexe مش على الملفات، فالنتيجة إن تاب
«الخبراء» بيقول «الملف مش موجود» وشاشة نهاية الشهر بتكتب «غير مراجَع» على حزم
متراجَعة — والحزم متحزّمة فعلًا.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from omni.core.frozen import resource_root


def test_the_source_run_finds_the_repository_root() -> None:
    """من الشجرة: أول مجلد فوق الكود فيه `config`."""
    root = resource_root()

    assert (root / "config").is_dir()
    assert (root / "pyproject.toml").is_file()


def test_a_bundle_answers_before_the_parents_do(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """في بناء مجمّد: `sys._MEIPASS` هو اللي بيتسأل الأول، مش عدّ الآباء."""
    bundle = tmp_path / "_internal"
    (bundle / "config").mkdir(parents=True)
    monkeypatch.setattr(sys, "_MEIPASS", str(bundle), raising=False)

    assert resource_root() == bundle
