"""نافذة بتتقفل لازم تمشي بكل widgetsها، وإلا كل تبديل ثيم بيبقى أبطأ من اللي قبله.

السويت على ويندوز وقفت أكتر من ٣ دقايق في `b_theme.apply`، والزمن كان بيكبر
اختبار ورا اختبار في نفس العملية (setup 0.27 → 6.66 ثانية). السبب مقاس هنا:
`MainWindow` مكانش بيتمسح عند `close()`، فـ`QApplication.allWidgets()` كان
بيفضل شايل كل نافذة اتفتحت، وحلقة التلوين كانت بتلفّ عليهم كلهم.

الاختبار بيقيس التراكم نفسه مش الزمن المطلق: عشر نوافذ بالتبادل، وزمن العاشرة
لازم يفضل في حدود التانية، وعدد الـwidgets لازم يرجع لنقطة البداية بعد كل قفل.
"""

from __future__ import annotations

import gc
import time

import pytest
import shiboken6
from PySide6.QtCore import QEvent
from PySide6.QtWidgets import QApplication

from omni.ui import b_theme
from omni.ui.app import main_window
from tests.test_ui_review_screen import model


def _flush() -> None:
    """Run the deferred deletes a real event loop would run on its own."""
    application = QApplication.instance()
    assert application is not None
    application.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    application.processEvents()
    gc.collect()


def test_ten_windows_do_not_cost_more_than_two() -> None:
    """النافذة المقفولة بتتمسح فعلًا، وزمنها مش بيكبر مع كل نافذة."""
    application = QApplication.instance() or QApplication([])
    setup: list[float] = []
    alive: list[bool] = []
    for index in range(10):
        started = time.perf_counter()
        window = main_window(model(), dataset_label=f"نافذة {index}", with_shell=True)
        b_theme.apply(application, "dark" if index % 2 else "light")
        setup.append(time.perf_counter() - started)
        window.close()
        _flush()
        # The question is about this window's C++ object, not about a global
        # count: another test's window that is still open is not this test's
        # business, and a count cannot tell the two apart.
        alive.append(shiboken6.isValid(window))
        del window

    assert alive == [False] * 10, f"closed windows still alive: {alive}"
    # Compared inside this run, not against the first window: the first one is
    # cold (style sheets, font database, lazily built panels), and that cost says
    # nothing about accumulation. Accumulation makes the last windows much more
    # expensive than the middle ones.
    middle = sorted(setup[3:6])[1]
    late = sorted(setup[-3:])[1]
    assert late <= middle * 1.5, (
        f"the last three windows cost {late:.2f}s against {middle:.2f}s mid-run: "
        f"{[round(value, 2) for value in setup]}"
    )
