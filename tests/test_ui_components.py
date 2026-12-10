"""The component library: kinds, tones, states, themes, and what it paints."""

from __future__ import annotations

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QFont, QStandardItem, QStandardItemModel
from PySide6.QtWidgets import QStyleOptionViewItem

from omni.ui.app import apply_theme, create_app
from omni.ui.components import (
    Alert,
    Badge,
    Button,
    Card,
    EmptyState,
    Field,
    NumericDelegate,
    SelectField,
    Skeleton,
    StyleGallery,
    Switch,
)
from omni.ui.components.qss import component_stylesheet
from omni.ui.theme import dark_theme, high_contrast_theme, light_theme
from omni.ui.tokens import load_tokens, token_names


@pytest.fixture(scope="module", autouse=True)
def app():
    """One application for the whole module, offscreen."""
    return create_app([])


def test_every_button_kind_sets_its_property() -> None:
    for kind in ("primary", "secondary", "ghost", "danger"):
        button = Button("حفظ", kind=kind)
        assert button.kind == kind
        assert button.accessibleName() == "حفظ"


def test_an_unknown_button_kind_is_refused() -> None:
    with pytest.raises(ValueError, match="unknown kind"):
        Button("حفظ", kind="tertiary")


def test_an_unknown_tone_is_refused() -> None:
    with pytest.raises(ValueError, match="unknown tone"):
        Badge("حالة", tone="purple")


def test_field_shows_and_clears_an_error() -> None:
    field = Field("اسم الحساب", "مثال")
    assert field.error.isHidden()
    field.set_error("الحقل مطلوب")
    assert field.error.text() == "الحقل مطلوب"
    assert field.error.isVisibleTo(field)
    assert field.edit.property("invalid") is True
    field.set_error("")
    assert field.error.isHidden()
    assert field.edit.property("invalid") is False


def test_field_keeps_what_the_user_typed() -> None:
    field = Field("اسم الحساب")
    field.edit.setText("الصندوق العام")
    assert field.text == "الصندوق العام"


def test_select_hands_back_the_chosen_option() -> None:
    select = SelectField("العملة", ["EGP", "USD", "EUR"])
    assert select.value == "EGP"
    select.combo.setCurrentIndex(1)
    assert select.value == "USD"


def test_switch_starts_from_its_argument() -> None:
    assert Switch("مفعّل", True).isChecked() is True
    assert Switch("موقوف").isChecked() is False


def test_badge_carries_its_tone() -> None:
    for tone in ("neutral", "success", "warning", "danger", "info"):
        assert Badge("تم", tone=tone).tone == tone


def test_card_hides_an_empty_title_and_takes_widgets() -> None:
    plain = Card()
    assert plain.heading.isHidden()
    titled = Card("المصادر")
    assert titled.heading.text() == "المصادر"
    badge = titled.add(Badge("جاهز", tone="success"))
    # الكارت بقى له رأس 28px زي التصميم، فالجسم جوه ودجت تحته. العقد اللي
    # الاختبار بيحرسه إن الكارت بيحتوي الودجت اللي بياخدها، مش إنها ابنه
    # المباشر.
    assert titled.isAncestorOf(badge)


def test_alert_dismiss_hides_it() -> None:
    alert = Alert("انتهى الاستيراد", tone="success")
    assert alert.tone == "success"
    assert alert.text == "انتهى الاستيراد"
    alert.dismiss.click()
    assert alert.isHidden()


def test_empty_state_teaches_and_can_carry_one_action() -> None:
    state = EmptyState("لا توجد بيانات", "استورد ملفاً للبدء.", "استيراد")
    assert state.title.text() == "لا توجد بيانات"
    assert state.hint.text() == "استورد ملفاً للبدء."
    assert state.action is not None
    assert EmptyState("لا توجد بيانات", "ابدأ.").action is None


def test_skeleton_bars_follow_the_token_row_height() -> None:
    skeleton = Skeleton(3)
    row = load_tokens("light").size["row"]
    assert len(skeleton.bars) == 3
    assert all(bar.height() == row // 2 for bar in skeleton.bars)


def test_numeric_delegate_switches_on_tabular_figures() -> None:
    model = QStandardItemModel(1, 2)
    model.setItem(0, 0, QStandardItem())
    model.setItem(0, 1, QStandardItem())
    model.setData(model.index(0, 0), 1234.5, Qt.ItemDataRole.DisplayRole)
    model.setData(model.index(0, 1), "نص", Qt.ItemDataRole.DisplayRole)
    delegate = NumericDelegate()
    option = QStyleOptionViewItem()
    option.font = QFont("Some Other Family", 5)
    delegate.initStyleOption(option, model.index(0, 0))
    assert option.font.family() == delegate.numeric_font.family()
    option.font = QFont("Some Other Family", 5)
    delegate.initStyleOption(option, model.index(0, 1))
    assert option.font.family() == "Some Other Family"


def test_component_stylesheet_resolves_every_palette_reference() -> None:
    for name in token_names():
        tokens = load_tokens(name)
        builders = {"light": light_theme, "dark": dark_theme, "high_contrast": high_contrast_theme}
        theme = builders[name]()
        sheet = component_stylesheet(theme)
        assert "okabe_ito" not in sheet
        assert tokens.resolved["accent"] in sheet
        assert "danger" in sheet


def test_component_stylesheet_is_identical_for_the_same_theme() -> None:
    assert component_stylesheet(light_theme()) == component_stylesheet(light_theme())
    assert component_stylesheet(light_theme()) != component_stylesheet(dark_theme())


@pytest.mark.parametrize("name", ["light", "dark", "high_contrast"])
def test_gallery_builds_and_paints_every_component(name: str) -> None:
    application = create_app([])
    apply_theme(application, name)
    gallery = StyleGallery(name)
    gallery.resize(1100, 760)
    gallery.show()
    application.processEvents()
    assert len(gallery.buttons) == 4
    assert len(gallery.badges) == 5
    assert len(gallery.alerts) == 4
    assert len(gallery.fields) == 1
    image = gallery.grab().toImage()
    assert image.width() == 1100
    assert image.height() == 760
    colours = {image.pixel(x, y) for x in range(0, 1100, 37) for y in range(0, 760, 41)}
    assert len(colours) > 10, "the gallery painted a flat rectangle"
    gallery.close()
