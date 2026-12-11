"""عنوان العمود اللي أطول من عموده بيتقص بعلامة، مش في نص الحرف.

العيب اللي الاختبار ده بيحرسه: رأس الجدول كان بيقص العنوان من غير أي علامة
(«ة جدا اللي م»)، فالقارئ مايعرفش إن في كلام ناقص.
"""

from __future__ import annotations

import os

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtGui import QFontMetrics
from PySide6.QtWidgets import QApplication

from omni.ui.components.data_table import Column, DataTable

LONG = "الملاحظة الطويلة جدا اللي مش هتدخل خالص"


@pytest.fixture(scope="module", autouse=True)
def app():
    """One application for the whole file."""
    return QApplication.instance() or QApplication([])


def test_the_header_elides_a_long_title_instead_of_clipping_it() -> None:
    table = DataTable([Column("note", LONG, kind="text", align="start", width=70)])
    table.resize(400, 200)
    table.set_rows([{"note": "سطر"}])
    header = table.view.horizontalHeader()
    assert header.textElideMode() == Qt.TextElideMode.ElideRight


def test_the_elided_title_keeps_the_start_of_the_sentence() -> None:
    """اللي بيفضل من العنوان هو بدايته، والقص معليه علامة."""
    table = DataTable([Column("note", LONG, kind="text", align="start", width=70)])
    table.resize(400, 200)
    table.set_rows([{"note": "سطر"}])
    header = table.view.horizontalHeader()
    metrics = QFontMetrics(header.font())
    shown = metrics.elidedText(LONG, header.textElideMode(), header.sectionSize(0) - 12)
    assert shown.startswith("الملاحظة"), shown
    assert shown.endswith("…"), shown
