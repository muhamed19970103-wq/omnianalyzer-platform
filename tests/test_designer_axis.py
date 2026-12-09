"""الرسم يفتح على عمود أرقام، والاختيار اللي مش بيتّرسم بيتقال بالعربي.

العيب اللي الاختبار ده بيحرسه: المحور الرأسي كان بيتحط على العمود التاني أياً
كان — فملف عموده التاني اسم عميل كان بيوقّع الرسم، والشاشة كانت بتطبع استثناء
بايثون خام: «could not convert string to float: 'شركة النور'».
"""

from __future__ import annotations

import os

import pandas as pd
import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from omni.ui.designer import ChartEditor, first_numeric_column


@pytest.fixture(scope="module", autouse=True)
def app():
    """One application for the whole file."""
    return QApplication.instance() or QApplication([])


def test_the_vertical_axis_opens_on_a_numeric_column(app) -> None:
    """المحور الرأسي بيبدأ على عمود أرقام، مش على العمود التاني بأي نوع."""
    frame = pd.DataFrame({"العميل": ["شركة النور", "شركة الأمل"], "المبلغ": [1250.0, -900.0]})
    editor = ChartEditor(frame)
    assert first_numeric_column(frame) == "المبلغ"
    assert editor.y_field.currentText() == "المبلغ"
    editor.close()


def test_a_choice_that_cannot_draw_is_refused_in_arabic(app) -> None:
    """اختيار مستحيل بيطلع جملة عربي، مش استثناء بايثون."""
    frame = pd.DataFrame({"العميل": ["شركة النور", "شركة الأمل"], "المبلغ": ["نص", "نص"]})
    editor = ChartEditor(frame)
    editor.y_field.setCurrentText("المبلغ")
    assert editor.refresh() is None
    shown = editor.preview.text()
    assert "could not convert" not in shown
    assert "Traceback" not in shown
    assert "مش قادرين" in shown
    editor.close()
