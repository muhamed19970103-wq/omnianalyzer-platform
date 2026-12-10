"""كل مدخل في الشريط الجانبي بيفتح تبويبًا حقيقيًا، أو مش موجود أصلًا.

زرار بيتداس عليه ومفيش حاجة بتحصل أسوأ من زرار مش موجود: المستخدم بيفتكر إن
البرنامج علّق. الاختبار ده بيدوس كل مدخل وبيقرا التبويب اللي فتح، مش بينادي
الدالة اللي المفروض تنادي.
"""

from __future__ import annotations

import os

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from omni import desktop
from omni.ui.shell.b_shell import NAV_ITEMS


@pytest.fixture(scope="module")
def window():
    """نافذة واحدة على عينة حقيقية، للملف كله."""
    app, built, facts = desktop.build_window(["--check"])
    built.shell._after_load(facts)
    # Shown on purpose: the session fixture in conftest destroys hidden
    # top-levels between tests (a window a test opened and never closed is what
    # made every later theme switch slower), and a window this fixture keeps for
    # the whole module must not look like one of those.
    built.show()
    for _ in range(3):
        app.processEvents()
    yield built
    built.close()


@pytest.mark.parametrize("key", [key for key, _label in NAV_ITEMS])
def test_every_nav_entry_opens_a_tab(window, key: str) -> None:
    """المدخل بيفتح تبويبًا، والتبويب اللي في المقدمة هو اللي المدخل بيقوله."""
    tabs = window.tabs
    before = tabs.currentIndex()
    opened = window.shell.navigate_side(key)
    assert opened is True, f"«{key}» مدخل ميت: مفيش تبويب وراه"
    after = tabs.currentIndex()
    target = window.shell._nav_screens()[key]
    assert tabs.currentWidget() is target, f"«{key}» فتح حاجة غير اللي بيقول عليها"
    assert window.shell.side_nav.current() == key, f"«{key}» مفتحش التحديد على نفسه"
    assert before != after or tabs.count() == 1


def test_a_nav_entry_with_no_screen_says_so_and_does_not_move(window) -> None:
    """مدخل بلا شاشة مابيلمعش ومابيغيّرش التبويب، وبيقوّل السبب."""
    before = window.tabs.currentIndex()
    opened = window.shell.navigate_side("no-such-destination")
    assert opened is False
    assert window.tabs.currentIndex() == before
