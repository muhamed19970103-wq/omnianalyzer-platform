"""الخاصية المرفوضة بتقول اسمها، مش «تعذّر قراءة الملف».

`OMNI-LICENCE-002` معناها إن الخاصية مش في إصدار المستخدم، والملف سليم. لما
`imports/service.py` كان بيحوّلها لـ`OMNI-IO-010` «تعذّر قراءة الملف»، المستخدم
كان بيقرا إن الملف باظ والبرنامج شغال.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from omni.core.exceptions import OmniError
from omni.imports import ImportRequest, preview
from omni.imports.service import LICENCE_CODE, refusal
from omni.readers import isolate


def test_a_licence_refusal_keeps_its_own_code_and_sentence(monkeypatch: pytest.MonkeyPatch) -> None:
    """الرفض بيوصل للمستخدم بكوده ونصه، ومش بيتحوّل لخطأ قراءة."""
    message = "«التعرف الضوئي على النصوص» مش متاح: الترخيص لا يشمله"
    monkeypatch.setattr(
        isolate,
        "run",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            isolate.IsolationError(f"[{LICENCE_CODE}] {message}")
        ),
    )

    with pytest.raises(OmniError) as caught:
        preview(ImportRequest(Path("scan.pdf"), "src"))

    assert caught.value.code == LICENCE_CODE
    assert "التعرف الضوئي" in caught.value.message
    assert "تعذّر قراءة الملف" not in caught.value.message


def test_a_broken_file_still_reads_as_a_broken_file(monkeypatch: pytest.MonkeyPatch) -> None:
    """والملف التالف لسه بيقول إنه تالف: الإصلاح مقلبش الحالة التانية."""
    monkeypatch.setattr(
        isolate,
        "run",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(isolate.IsolationError("the parser died")),
    )

    with pytest.raises(OmniError) as caught:
        preview(ImportRequest(Path("broken.csv"), "src"))

    assert caught.value.code == "OMNI-IO-010"
    assert "تعذّر قراءة الملف" in caught.value.message


def test_the_refusal_helper_reads_both_shapes() -> None:
    """الكود ممكن يوصل كخاصية على الخطأ، أو مكتوب جوه نصه."""

    class BlockedError(OmniError):
        def __init__(self) -> None:
            super().__init__("«العينة» مش متاح", code=LICENCE_CODE)

    first = refusal(BlockedError())
    second = refusal(RuntimeError(f"[{LICENCE_CODE}] «العينة» مش متاح"))

    assert first is not None
    assert second is not None
    assert first.code == second.code == LICENCE_CODE
    assert "«العينة»" in first.message
    assert "«العينة»" in second.message
