"""عنوان الكارت من غير رأس ليه بادينج، ومابيتقصّش على أي مقاس.

العيب اللي الاختبار ده بيحرسه: العنوان كان في (0، 0) من الكارت من غير أي
بادينج، فخط عربي بيطلع فوق سطر الأسماء بيتقصّ من فوق، وأول عنصر في الجسم
بيلمس العنوان. بان على شاشة «الفحص والضمان» لما الكارت اتضغط.
"""

from __future__ import annotations

import os

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QLabel


@pytest.fixture(scope="module")
def app():
    """One application for the module."""
    from omni.ui.app import create_app  # noqa: PLC0415

    return create_app([])


@pytest.mark.usefixtures("app")
def test_a_card_without_a_header_insets_its_title() -> None:
    """العنوان مش على الحد: بادينج فوق ومن الجنبين."""
    from omni.ui.components.cards import Card  # noqa: PLC0415

    card = Card("عنوان تجريبي", "light")
    margins = card.heading.contentsMargins()
    assert margins.top() > 0, "العنوان لسه ملزوق في الحد العلوي"
    assert margins.right() > 0, "العنوان لسه على الحد من الجنب"
    assert margins.left() > 0, "العنوان لسه على الحد من الجنب"
    assert margins.bottom() == 0, "بادينج تحت العنوان بيبعد الجسم عن عنوانه"


@pytest.mark.usefixtures("app")
def test_the_title_keeps_room_for_its_own_font_when_the_card_is_squeezed() -> None:
    """حتى لو الكارت اتضغط، سطر العنوان بيوسع للخط اللي جواه."""
    from omni.ui.components.cards import Card  # noqa: PLC0415

    card = Card("عنوان تجريبي", "light", stretch=False)
    card.resize(320, 60)
    card.show()
    try:
        QApplication.processEvents()
        heading: QLabel = card.heading
        needed = heading.fontMetrics().height() + heading.contentsMargins().top()
        assert heading.height() >= needed, "سطر العنوان أضيق من خطه، فبيتقصّ"
    finally:
        card.close()


@pytest.mark.usefixtures("app")
def test_a_card_with_a_header_row_is_untouched() -> None:
    """الكروت اللي ليها رأس (شريط 28px) مالهاش علاقة بالبادينج ده."""
    from omni.ui.components.cards import Card  # noqa: PLC0415

    card = Card("عنوان برأس", "light", header=True)
    assert card.header_band is not None
    assert card.heading.contentsMargins().top() == 0, "الرأس بياخد بادينجه من الشريط"
    assert card.heading.parent() is card.header_band
