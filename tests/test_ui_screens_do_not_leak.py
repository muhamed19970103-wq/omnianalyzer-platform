"""الشاشة اللي بتتقفل لازم تتمسح فعلًا، ومش بتسيب فولدر وراها في /tmp.

DF-18 كان مسجّل بتسريبة 2.7 ميجا لكل شاشة. القياس اللي طلّع الرقم ده كان بيعمل
`deleteLater()` وبعدها `processEvents()` بس، و`processEvents()` لوحده مش بيوصّل
أحداث `DeferredDelete`، فـ200 دورة سابت 200 شاشة عايشة بـC++ object شغّال،
والزيادة كانت الشاشات نفسها مش تسريبة. الاختبار ده بيعمل اللي حلقة الأحداث
بتعمله، وبيحرس الحاجتين: صفر كائنات عايشة بعد القفل، وسقف ذاكرة بعد 200 دورة.
"""

from __future__ import annotations

import gc
import os
import tempfile
import time
from pathlib import Path

import pytest
import shiboken6
from PySide6.QtCore import QEvent
from PySide6.QtWidgets import QApplication

from omni.ui.scratch import EXPORT_KEEP_DAYS, prune_exports, scratch_folder
from omni.ui.views.dashboards import DashboardsScreen
from omni.viz.models import MarkType

#: ما فوقه يعتبر تسريبة: السقف اللي اتفقنا عليه 10 ميجا على 200 دورة.
CEILING_MB = 10.0


def _flush() -> None:
    """ينفّذ الحذف المؤجّل اللي حلقة الأحداث بتنفّذه في البرنامج الشغّال."""
    application = QApplication.instance()
    assert application is not None
    application.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    application.processEvents()
    gc.collect()


def _rss_mb() -> float:
    """ذاكرة العملية المقيمة، من `/proc` (لينكس فقط)."""
    for line in Path("/proc/self/status").read_text(encoding="utf-8").splitlines():
        if line.startswith("VmRSS:"):
            return int(line.split()[1]) / 1024.0
    return 0.0


def test_a_closed_screen_leaves_no_cpp_object() -> None:
    """٤٠ شاشة تفتح وتتقفل: كل واحدة لازم تموت، مش تفضل في `allWidgets`."""
    application = QApplication.instance() or QApplication([])
    screens = []
    for _ in range(40):
        screen = DashboardsScreen(None, "light", None)
        screen.show()
        application.processEvents()
        screen.close()
        screen.deleteLater()
        _flush()
        screens.append(screen)
    alive = [shiboken6.isValid(screen) for screen in screens]
    assert alive == [False] * 40, f"closed screens still alive: {alive}"


def test_a_screen_does_not_make_its_own_scratch_folder() -> None:
    """فولدر واحد للعملية: الشاشتين بتكتبوا في نفس الفولدر بأسماء مختلفة."""
    first = DashboardsScreen(None, "light", None)
    second = DashboardsScreen(None, "light", None)
    assert first._folder == second._folder == scratch_folder("dash")
    assert first.export_current() != second.export_current()
    assert Path(first.export_current()).parent == scratch_folder("export", keep=True)


@pytest.mark.skipif(
    not Path("/proc/self/status").exists(),
    reason="RSS is read from /proc, so this machine cannot answer the question",
)
def test_two_hundred_screens_stay_under_the_memory_ceiling() -> None:
    """الذاكرة بعد 200 دورة مش بتزيد 10 ميجا عن اللي بعد 50 (كانت 534)."""
    application = QApplication.instance() or QApplication([])
    samples: dict[int, float] = {}
    for index in range(200):
        screen = DashboardsScreen(None, "light", None)
        screen.show()
        application.processEvents()
        screen.close()
        screen.deleteLater()
        _flush()
        del screen
        if index % 50 == 49:
            samples[index + 1] = _rss_mb()
    grown = samples[200] - samples[50]
    assert grown < CEILING_MB, (
        f"200 screens grew {grown:+.1f} MB over the 50-cycle mark: "
        f"{[round(value, 1) for value in samples.values()]}"
    )


def test_two_screens_open_at_once_never_share_a_picture() -> None:
    """شاشتين فاتحين مع بعض: كل واحدة بترسم في ملفها، فمحدش بيمسح صورة التانية."""
    application = QApplication.instance() or QApplication([])
    screens = []
    for _ in range(2):
        screen = DashboardsScreen(None, "light", None)
        screen.show()
        application.processEvents()
        screens.append(screen)
    rows = [{"group": f"مجموعة {index}", "amount": float(index * 10)} for index in range(3)]
    paths = []
    for screen in screens:
        assert screen.bars is not None
        spec = screen._spec(
            MarkType.COLUMN, "قياس", "group", "amount", x_title="المجموعة", y_title="المبلغ"
        )
        screen._draw(screen.bars, spec, rows, "bars")
        paths.append(screen._folder / f"bars-{screen._scratch}.png")
    assert paths[0] != paths[1], f"the two screens drew into the same file: {paths[0]}"
    assert all(path.exists() for path in paths), f"missing pictures: {[str(p) for p in paths]}"


def test_the_export_folder_is_the_same_one_in_every_run() -> None:
    """فولدر التصدير اسمه ثابت: فولدر عشوائي لكل تشغيل كان هيسيب فولدر كل تشغيل."""
    export = scratch_folder("export", keep=True)
    assert export == Path(tempfile.gettempdir()) / "omni-export"
    assert export.is_dir()


def test_exports_older_than_a_week_go_and_nothing_else_is_touched() -> None:
    """التصدير الأقدم من أسبوع بيتمسح، والجديد سايبه، وفولدر الرسم ما بيتلمسش."""
    export = scratch_folder("export", keep=True)
    old = export / "dashboards-export-old.csv"
    fresh = export / "dashboards-export-fresh.csv"
    old.write_text("قديم", encoding="utf-8")
    fresh.write_text("جديد", encoding="utf-8")
    week_and_a_bit = time.time() - (EXPORT_KEEP_DAYS + 1) * 86_400
    os.utime(old, (week_and_a_bit, week_and_a_bit))
    rendered = scratch_folder("dash") / "bars-keep.png"
    rendered.write_bytes(b"x")
    os.utime(rendered, (week_and_a_bit, week_and_a_bit))

    removed = prune_exports()

    assert removed >= 1
    assert not old.exists(), "an export older than a week was kept"
    assert fresh.exists(), "an export from today was deleted"
    assert rendered.exists(), "pruning exports touched a rendered picture"
