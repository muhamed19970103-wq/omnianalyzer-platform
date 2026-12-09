"""The desktop entry point: it builds a real window from real data."""

from __future__ import annotations

import os

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from omni import __version__
from omni.desktop import EXIT_OK, build_window, main


def test_check_builds_the_window_and_exits_cleanly(capsys) -> None:
    code = main(["--check"])
    assert code == EXIT_OK
    printed = capsys.readouterr().out
    assert __version__ in printed
    assert "دفتر أستاذ تجريبي" in printed


def test_the_window_holds_the_sample_rows_and_tabs() -> None:
    _app, window, facts = build_window(["--check"])
    assert facts["rows"] == 36
    assert facts["columns"] == 6
    assert facts["tabs"] >= 4
    assert window.shell is not None
    assert window.shell.templates is not None
    assert window.shell.import_screen is not None
    window.close()


def test_it_opens_a_file_it_is_given(tmp_path) -> None:
    target = tmp_path / "ledger.csv"
    target.write_text("البند,المبلغ\nإيجار,12000\nرواتب,85000\n", encoding="utf-8")  # noqa: RUF001
    _app, window, facts = build_window(["--check", "--file", str(target)])
    assert facts["rows"] == 2
    assert facts["dataset"] == "ledger.csv"
    window.close()


def test_a_missing_file_is_refused(tmp_path) -> None:
    with pytest.raises(SystemExit, match="الملف غير موجود"):
        build_window(["--check", "--file", str(tmp_path / "ghost.csv")])


def test_an_unknown_sample_is_refused() -> None:
    with pytest.raises(SystemExit, match="مشروع نموذجي غير معروف"):
        build_window(["--check", "--sample", "لا-يوجد"])


def test_the_third_palette_is_refused_in_arabic() -> None:
    """الثيم التالت مش جاهز: السطر بيقولها بالعربي مش بيموت في design.check_mode.

    الثيم ده بيقع `--check` لأن مكتبة المكوّنات بترسم وضعين، وثيم بيوقع أسوأ من
    ثيم مش موجود. التوكنز بتاعته باقية في الشجرة لشغل تصميم بعدين.
    """
    with pytest.raises(SystemExit) as stopped:
        build_window(["--theme", "high_contrast", "--check"])
    assert "مش جاهز" in str(stopped.value)


def test_the_capture_shoots_exactly_the_two_drawable_themes() -> None:
    """التصوير بيصوّر الوضعين اللي الشاشات بترسمهم بالظبط."""
    from scripts.capture_shell import THEMES

    assert THEMES == ("light", "dark")


def test_a_file_named_on_the_command_line_reaches_every_screen(tmp_path) -> None:
    """ملف من سطر الأوامر يوصل للتحليل والمراجعة والفحص، مش الجدول بس.

    المسار ده هو اللي بيستخدمه اختصار ويندوز و«افتح بـ»، وكان بيبني النافذة
    مباشرة من غير ما ينادي خطوة ما بعد التحميل، فالتلات شاشات كانت بتقول
    «لا جدول مفتوح بعد» على ملف مفتوح.
    """
    from omni.branding.catalog import t

    path = tmp_path / "قيود.csv"
    path.write_text("العميل,المبلغ\nشركة النور,1250\nشركة النور,-900\n", encoding="utf-8")
    _app, window, _facts = build_window(["--file", str(path), "--check"])
    shell = window.shell
    assert shell.analysis.rows(), "التحليل لسه فاضي على ملف مفتوح"
    assert shell.analysis._summary_label.text() != t("shell.analysis.empty")
    assert shell.assurance._source is not None, "الفحص لسه من غير مصدر"
    assert shell.review_screen._model is not None, "المراجعة لسه من غير موديل"
