"""العروض المحفوظة بتتكتب في ملف المشروع، وملف قديم من غيرها بيفتح عادي."""

from __future__ import annotations

import json
import os

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from omni import desktop
from omni.ui.project_file import load_project, save_project
from omni.viz.dashboard import Bookmark


@pytest.fixture(scope="module")
def window():
    """One real window on a sample project."""
    app, built, facts = desktop.build_window(["--check"])
    built.shell._after_load(facts)
    built.show()
    for _ in range(3):
        app.processEvents()
    yield built, facts
    built.close()


def test_a_view_saved_on_the_screen_reaches_the_project_state(window) -> None:
    built, _facts = window
    dashboard = built.shell.dashboard
    dashboard.save_bookmark("عرض الضريبة")
    state = built.shell.project_state()
    names = [bookmark.name for bookmark in state.bookmarks]
    assert "عرض الضريبة" in names


def test_the_file_carries_the_views_and_reads_them_back(window, tmp_path) -> None:
    built, _facts = window
    built.shell.dashboard.save_bookmark("عرض المبيعات")
    state = built.shell.project_state()
    target = save_project(tmp_path / "proj.omniproj.json", state)

    written = json.loads(target.read_text(encoding="utf-8"))
    assert "bookmarks" in written
    assert "عرض المبيعات" in [item["name"] for item in written["bookmarks"]]

    back = load_project(target)
    assert [bookmark.name for bookmark in back.bookmarks] == [
        bookmark.name for bookmark in state.bookmarks
    ]


def test_loading_a_project_puts_its_views_back_on_the_screen(window) -> None:
    built, _facts = window
    dashboard = built.shell.dashboard
    dashboard.set_bookmarks([Bookmark(name="عرض من الملف", parameters={"measure": "المبلغ"})])
    assert "عرض من الملف" in dashboard.bookmarks()


def test_a_project_file_written_before_the_views_existed_still_opens(tmp_path) -> None:
    """ملف مشروع قديم مفيهوش المفتاح ده بيفتح بقائمة فاضية، مش بيفشل."""
    old = {
        "format": 1,
        "source": "",
        "source_hash": "",
        "dataset": "دفتر قديم",
        "theme": "light",
        "filters": {},
        "chart": {},
        "saved_at": "2026-01-01T00:00:00+00:00",
        "decisions": [],
    }
    path = tmp_path / "old.omniproj.json"
    path.write_text(json.dumps(old, ensure_ascii=False), encoding="utf-8")
    project = load_project(path)
    assert project.bookmarks == []
    assert project.dataset == "دفتر قديم"
