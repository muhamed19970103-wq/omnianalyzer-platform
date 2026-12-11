"""The status pill: two vocabularies, the design's tones, and the catalog's words."""

from __future__ import annotations

import re

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication

from omni.branding import catalog as strings
from omni.ui.components import design
from omni.ui.components.labels import text
from omni.ui.components.status import (
    ACCOUNTING_STATES,
    AUDIT_STATES,
    STATES,
    StatusBadge,
    label_of,
    tone_of,
)


@pytest.fixture(scope="module", autouse=True)
def app():
    """One application for the module, offscreen."""
    existing = QApplication.instance()
    return existing if isinstance(existing, QApplication) else QApplication([])


def test_both_vocabularies_are_known() -> None:
    assert ACCOUNTING_STATES == ("ok", "tagged", "diff", "review")
    assert AUDIT_STATES == ("error", "warning", "note")
    assert STATES == ACCOUNTING_STATES + AUDIT_STATES


def test_every_state_has_its_tone() -> None:
    expected = {
        "ok": "success",
        "tagged": "warning",
        "diff": "danger",
        "review": "info",
        "error": "danger",
        "warning": "warning",
        "note": "info",
    }
    for state, tone in expected.items():
        assert tone_of(state) == tone


def test_every_state_has_its_word_from_the_catalog() -> None:
    for state in STATES:
        words = label_of(state)
        assert words
        assert re.search(r"[A-Za-z]", words) is None, f"{state} shows Latin letters"


def test_an_unknown_state_is_refused() -> None:
    with pytest.raises(ValueError, match="unknown state"):
        StatusBadge("maybe")
    with pytest.raises(ValueError, match="unknown state"):
        label_of("maybe")


def test_the_pill_is_painted_from_the_design_state() -> None:
    badge = StatusBadge("ok", "light")
    sheet = badge.styleSheet()
    assert design.state_fill("badge_status", "ok", "light") in sheet
    assert design.state_ink("badge_status", "ok", "light") in sheet
    assert f"{design.radius('badge')}px" in sheet
    assert design.state_fill("badge_status", "danger", "light") in StatusBadge("diff").styleSheet()


def test_the_pill_changes_its_word_and_its_colour_together() -> None:
    badge = StatusBadge("ok")
    assert badge.text() == "سليم"
    badge.set_state("diff")
    assert badge.text() == "فرق"
    assert badge.state == "diff"
    assert badge.tone == "danger"
    assert badge.accessibleName() == "فرق"


def test_the_dark_mode_paints_the_dark_tokens() -> None:
    badge = StatusBadge("note", "light")
    badge.set_theme("dark")
    assert badge.mode == "dark"
    assert design.state_ink("badge_status", "info", "dark") in badge.styleSheet()
    assert design.state_ink("badge_status", "info", "light") not in badge.styleSheet()


#: كل كلمة بترسمها المكتبة. الكتالوج هو المصدر الوحيد، فالقايمة دي هي اللي
#: بتتأكد إنها موجودة بالعربي والإنجليزي.
COMPONENT_KEYS = (
    "components.status.ok",
    "components.status.tagged",
    "components.status.diff",
    "components.status.review",
    "components.status.error",
    "components.status.warning",
    "components.status.note",
    "components.table.range",
    "components.table.rows.one",
    "components.table.rows.two",
    "components.table.rows.few",
    "components.table.rows.many",
    "components.table.rows_per_page",
    "components.table.page",
    "components.table.empty",
    "components.table.previous",
    "components.table.next",
    "components.filter.search",
    "components.filter.columns",
    "components.filter.collapse",
    "components.filter.more",
)


def test_the_library_words_are_in_both_catalogs() -> None:
    """كل كلمة في المكتبة موجودة في الكتالوج بالعربي والإنجليزي، ومش فاضية."""
    for locale in strings.LOCALES:
        words = strings.load_catalog(locale)
        for key in COMPONENT_KEYS:
            assert words.get(key, "").strip(), f"{locale}:{key}"


def test_every_library_arabic_word_is_arabic() -> None:
    """الكلمة العربية مفيهاش حروف لاتينية، والقالب بيفضل قالب."""
    words = strings.load_catalog("ar")
    for key in COMPONENT_KEYS:
        bare = re.sub(r"\{[a-z]+\}", "", words[key])
        assert re.search(r"[A-Za-z]", bare) is None, key


def test_a_word_the_catalog_lacks_is_refused() -> None:
    """مفيش جدول بديل في الكود: مفتاح مش في الكتالوج = خطأ، مش نص مخترع."""
    with pytest.raises(strings.CatalogError):
        text("components.table.nowhere")
