"""رقم الفلوس ما بيتقصّش على الشاشة: بيظهر كامل أو ما يظهرش.

عمود «الملاحظة» في شاشة الضمان كان بيقصّ المبلغ: على عرض ٩٠٠ بكسل اتكتب
«بمبلغ 00.00» بدل «بمبلغ 5,000.00»، و«المدين 00.00» بدل «المدين 51,981.00».
`QFontMetrics.elidedText` بتقصّ في نص الرقم، والقصّ ده بيدّي رقمًا غلط مقروء —
وده أخطر من خانة فاضية، لأن القارئ مش هيعرف إن في رقم ضاع.

القاعدة اللي بيقيسها الملف ده: كل رقم في النص المرسوم لازم يكون رقم كامل موجود
في النص الأصلي بنفس الحروف. ممنوع جزء من رقم.
"""

from __future__ import annotations

import re

import pytest
from PySide6.QtGui import QFont, QFontMetrics
from PySide6.QtWidgets import QApplication

from omni.ui.components.data_table import MONEY_TOKEN, fitted_words


@pytest.fixture(scope="module")
def full() -> QFontMetrics:
    """Metrics of the app's own font, with the application the table needs."""
    application = QApplication.instance() or QApplication([])
    metrics = QFontMetrics(QFont())
    assert application is not None
    return metrics


#: نصوص حقيقية من عمود الملاحظة، وواحد ملهوش رقم أصلًا.
NOTES = [
    "قيد من طرف واحد بمبلغ 5,000.00 على حساب الصندوق",
    "المدين 51,981.00 والدائن 48,000.00 في القيد JV-7",
    "الرصيد الافتتاحي 1,234,567.89 لا يطابق 1,234,000.00",
    "لا يوجد رقم في هذه الملاحظة إطلاقًا",
]


def _figures(text: str) -> list[str]:
    return [match.group(0) for match in MONEY_TOKEN.finditer(text)]


@pytest.mark.parametrize("width", [400, 330, 250, 200, 180, 150, 120])
@pytest.mark.parametrize("note", NOTES)
def test_every_figure_drawn_is_a_whole_figure_from_the_note(
    note: str, width: int, full: QFontMetrics
) -> None:
    """اللي بيتكتب على الشاشة فيه أرقام كاملة بس، مش أجزاء أرقام."""
    drawn = fitted_words(full, note, width)
    whole = _figures(note)
    for figure in _figures(drawn):
        assert figure in whole, f"{figure!r} is a cut figure in {drawn!r}"
        assert note.count(figure) >= 1


@pytest.mark.parametrize("note", NOTES)
def test_a_note_that_fits_is_drawn_whole(note: str, full: QFontMetrics) -> None:
    """الملاحظة اللي داخلة في الخانة بتتكتب كاملة، من غير نقطة قطع."""
    wide = full.horizontalAdvance(note) + 40
    assert fitted_words(full, note, wide) == note


@pytest.mark.parametrize("width", [400, 330, 250, 200, 180])
def test_the_note_figure_survives_the_cut(width: int, full: QFontMetrics) -> None:
    """المبلغ بيفضل على الشاشة ولو الجملة حواليه اتشالت."""
    note = "قيد من طرف واحد بمبلغ 5,000.00 على حساب الصندوق"
    assert "5,000.00" in fitted_words(full, note, width)


def test_no_partial_figure_is_ever_drawn(full: QFontMetrics) -> None:
    """حارس على الحالة اللي اتشافت: «بمبلغ 00.00» مش تظهر تاني."""
    note = "قيد من طرف واحد بمبلغ 5,000.00 على حساب الصندوق"
    for width in range(120, 420, 10):
        drawn = fitted_words(full, note, width)
        assert not re.search(r"(?<![\d,])00\.00", drawn), f"cut figure at {width}: {drawn!r}"
