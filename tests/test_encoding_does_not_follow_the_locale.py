"""الترميز بيتحدد من البايتات، مش من إعداد الجهاز.

على ويندوز الترميز الافتراضي للجهاز مش utf-8 (عند محمد cp1256). لو أي قارئ
ورّث الترميز من المنصة، ملف عربي مكتوب UTF-8 كان هيتقرا غلط على جهازه بس.
الاختبارات دي بتثبت إن القرار من البايتات: بنغيّر `locale.getpreferredencoding`
لـcp1256 وبنطلب نفس القرار.
"""

from __future__ import annotations

import locale
from pathlib import Path

import pytest

from omni.ingest.encoding import decode_text, detect_encoding
from omni.ingest.readers import read_text_sheet

ARABIC = "الاسم,المبلغ\nأحمد,1200\nفاطمة,900\n"


def _pretend_windows(monkeypatch: pytest.MonkeyPatch, codepage: str = "cp1256") -> None:
    monkeypatch.setattr(locale, "getpreferredencoding", lambda _do_setlocale=True: codepage)


def test_a_utf8_file_is_utf8_even_when_the_machine_says_cp1256(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """ملف UTF-8 بيتقري UTF-8 مهما كان إعداد الجهاز."""
    _pretend_windows(monkeypatch)
    guess = detect_encoding(ARABIC.encode("utf-8"))
    assert guess.encoding == "utf-8"
    assert guess.method in {"utf8-strict", "bom"}


def test_a_cp1256_file_is_cp1256_even_when_the_machine_says_utf8(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """وملف cp1256 بيتقري cp1256 حتى لو الجهاز على utf-8."""
    _pretend_windows(monkeypatch, "utf-8")
    guess = detect_encoding(ARABIC.encode("cp1256"))
    assert guess.encoding in {"cp1256", "windows-1256"}


def test_the_sheet_reader_returns_arabic_text_on_a_cp1256_machine(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """القارئ نفسه: نفس الحروف على أي إعداد جهاز."""
    _pretend_windows(monkeypatch)
    path = tmp_path / "q.csv"
    path.write_bytes(ARABIC.encode("cp1256"))

    sheet, used = read_text_sheet(path)
    assert used in {"cp1256", "windows-1256"}
    assert sheet.rows[0] == ["الاسم", "المبلغ"]
    assert sheet.rows[1] == ["أحمد", "1200"]


def test_decode_text_never_falls_back_to_the_locale(monkeypatch: pytest.MonkeyPatch) -> None:
    """`decode_text` بيقول الترميز اللي استخدمه، ومش بيورثه من المنصة."""
    _pretend_windows(monkeypatch)
    text, guess = decode_text(ARABIC.encode("utf-8"))
    assert guess.encoding == "utf-8"
    assert "أحمد" in text
