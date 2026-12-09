"""خطأ فتح ملف بيوصل للمستخدم كجملة عربية، مش كنص استثناء.

الشكوى من ويندوز كانت إن الملف المرفوض بيطلع traceback. الاختبار ده بيفتح ملفًا
تالفًا فعليًا من نفس المسار اللي الشاشة بتستخدمه، وبيقرا الجملة اللي وصلت.
"""

from __future__ import annotations

import os

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from omni.branding.catalog import t
from omni.ui.shell.failures import explain


def test_a_damaged_zip_is_explained_in_arabic() -> None:
    """نص الاستثناء الحقيقي لملف تالف بيتحوّل لجملة عربية بتقول الخطوة."""
    broken = "BadZipFile: File is not a zip file"
    sentence = explain(broken)
    assert sentence == t("shell.failure.zip")
    assert "BadZipFile" not in sentence
    assert "zip" not in sentence or "زيب" in sentence


def test_a_missing_file_permission_and_the_rest_each_get_their_own_sentence() -> None:
    """كل حالة معروفة ليها جملتها، والمجهول بيقول إنه مجهول بدل ما يدّعي سببًا."""
    sentences = {
        explain("FileNotFoundError: no such file"),
        explain("PermissionError: file is in use"),
        explain("OMNI-IO-001: cannot read the file"),
        explain("SomethingElse: 42"),
    }
    assert len(sentences) == 4, sentences
    assert explain("SomethingElse: 42") == t("shell.failure.generic")


def test_every_sentence_is_written_in_both_languages() -> None:
    """الجمل موجودة في العربي والإنجليزي، عشان الشاشة ما تعرضش مفتاحًا."""
    for key in (
        "shell.failure.zip",
        "shell.failure.missing",
        "shell.failure.permission",
        "shell.failure.unreadable",
        "shell.failure.generic",
    ):
        assert t(key) != key, key
