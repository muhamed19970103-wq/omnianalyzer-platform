"""سجل الإقلاع ما يسكتش: لو المسار الأساسي مش قابل للكتابة، يتحول ويقول ليه.

البناء المجمّع على ويندوز اشتغل وخرج بـ0 وما كتبش سطر واحد، فمحمد شاف برنامج
بيقفل من غير نافذة ولا رسالة. السبب: `log_startup` كان بيبلع `OSError` ويرجع.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from omni import desktop


def test_a_primary_log_that_cannot_be_written_falls_back_and_says_so(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """مسار أساسي مستحيل (مجلد والده ملف) → الكتابة في مجلد مؤقت + سبب مسجّل."""
    blocker = tmp_path / "not-a-directory"
    blocker.write_text("x", encoding="utf-8")
    monkeypatch.setenv("OMNI_STARTUP_LOG", str(blocker / "startup.log"))
    fallback = tmp_path / "fallback" / "startup.log"
    monkeypatch.setattr(desktop, "_FALLBACK_LOG", None)
    monkeypatch.setattr(desktop, "fallback_log_path", lambda: fallback)

    desktop.log_startup("OMNI-STARTUP-OK test")

    assert fallback.exists(), "the line was dropped instead of written somewhere"
    text = fallback.read_text(encoding="utf-8")
    assert "OMNI-STARTUP-LOG-FALLBACK" in text, "the move was not explained"
    assert "OMNI-STARTUP-OK test" in text


def test_the_log_target_is_reported_before_anything_is_written(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """التقرير بيقول المسار وهل مجلده قابل للكتابة، من غير ما يكتب سطر."""
    target = tmp_path / "state" / "OmniAnalyzer" / "startup.log"
    monkeypatch.setenv("OMNI_STARTUP_LOG", str(target))
    monkeypatch.setattr(desktop, "_FALLBACK_LOG", None)

    report = desktop.log_target_report()

    assert report["path"] == str(target)
    assert report["parent_writable"] is True
    assert report["problem"] == ""
    assert target.exists() is False
