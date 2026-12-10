"""The shell: home, palette, search, breadcrumbs, job centre and notices."""

from __future__ import annotations

import os
from pathlib import Path

import duckdb
import pandas as pd
import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from omni.imports import ImportRequest, preview
from omni.ui.app import create_app, main_window
from omni.ui.grid import DuckTableModel
from omni.ui.jobs import TaskRunner, count_steps
from omni.ui.shell import Breadcrumbs, HomeScreen, JobCenter
from omni.ui.shell.import_screen import ImportScreen
from omni.ui.shell.notifications import NotificationCenter
from omni.ui.shell.palette import collect_actions
from omni.ui.shell.templates_gallery import TemplateGallery
from omni.ui.shell.tour import STEPS, GuidedTour


def model() -> DuckTableModel:
    """A small dataset, enough to give the shell something to search."""
    frame = pd.DataFrame(
        {
            "finding": ["نقص مستندات", "خطأ تسجيل", "تأخر سداد"],
            "amount": [1200.5, -350.0, 98000.0],
        }
    )
    connection = duckdb.connect()
    connection.register("src", frame)
    return DuckTableModel(connection, "src")


@pytest.fixture(scope="module", autouse=True)
def app():
    """One application for the whole module."""
    return create_app([])


@pytest.fixture
def window():
    """A window with the shell installed."""
    win = main_window(model(), dataset_label="مجموعة تجريبية", with_shell=True)
    yield win
    win.close()


def test_the_shell_installs_home_first(window) -> None:
    assert window.shell is not None
    assert window.tabs.tabText(window.shell.home_index) == "الرئيسية"
    assert window.tabs.currentWidget() is window.shell.home


def test_breadcrumbs_trail_project_dataset_screen(window) -> None:
    shell = window.shell
    assert shell.breadcrumbs is not None
    assert shell.breadcrumbs.labels()[0] == "المشروع"
    assert shell.breadcrumbs.labels()[1] == "مجموعة تجريبية"
    # الجدول مش تبويب لوحده؛ بنطلب تبويب البيانات بالكارت اللي جواه الجدول.
    window.tabs.setCurrentWidget(window.data_card)
    assert shell.breadcrumbs.labels()[-1] == "البيانات"


def test_a_breadcrumb_segment_announces_its_role() -> None:
    crumbs = Breadcrumbs()
    seen: list[str] = []
    crumbs.segment_clicked.connect(seen.append)
    crumbs.set_path([("المشروع", "project"), ("البيانات", "tab")])
    crumbs.buttons[0].click()
    assert seen == ["project"]
    assert crumbs.labels() == ["المشروع", "البيانات"]


def test_the_palette_lists_the_windows_own_actions(window) -> None:
    palette = window.shell.open_palette()
    labels = palette.visible_labels()
    assert any("تحديث" in label for label in labels)
    assert any("لوحة الأوامر" in label for label in labels)


def test_the_palette_filters_as_you_type(window) -> None:
    palette = window.shell.open_palette()
    shown = palette.set_query("نسخ")
    assert len(shown) == 1
    assert "نسخ الخلية" in palette.visible_labels()[0]


def test_the_palette_runs_the_chosen_action(window) -> None:
    palette = window.shell.open_palette()
    palette.set_query("تحديث")
    action = palette.activate()
    assert action is not None
    assert action.text() == "تحديث"


def test_the_palette_refuses_an_empty_list(window) -> None:
    palette = window.shell.open_palette()
    assert palette.set_query("لا يوجد أمر بهذا الاسم") == []
    assert palette.activate() is None


def test_collect_actions_skips_blank_names(window) -> None:
    actions = collect_actions(window)
    assert actions
    assert all(action.text().strip() for action in actions)


def test_search_finds_columns_of_the_open_project(window) -> None:
    search = window.shell.search
    assert search is not None
    hits = search.set_query("amount")
    assert [hit[1] for hit in hits] == ["amount"]
    assert search.results.count() == 1


def test_search_announces_the_chosen_hit(window) -> None:
    search = window.shell.search
    seen: list[tuple[str, str]] = []
    search.hit_chosen.connect(lambda kind, label: seen.append((kind, label)))
    search.set_query("finding")
    hit = search.choose_first()
    assert hit is not None
    assert hit[1] == "finding"
    assert seen == [("column", "finding")]
    assert window.catalog_filter.text() == "finding"


def test_search_clears_on_an_empty_query(window) -> None:
    search = window.shell.search
    assert search.set_query("") == []
    assert search.results.count() == 0


def test_notifications_count_and_mark_read() -> None:
    centre = NotificationCenter()
    seen: list[int] = []
    centre.unread_changed.connect(seen.append)
    centre.push("انتهى الاستيراد", "success")
    centre.push("تحذير في العمود", "warning")
    assert centre.unread_count == 2
    assert seen[-1] == 2
    assert centre.mark_all_read() == 2
    assert centre.unread_count == 0
    assert seen[-1] == 0


def test_notifications_refuse_an_unknown_tone() -> None:
    centre = NotificationCenter()
    with pytest.raises(ValueError, match="unknown tone"):
        centre.push("رسالة", "purple")


def test_the_shell_pushes_a_notice(window) -> None:
    window.shell.notify("جاهز", "success")
    assert window.shell.notifications.unread_count == 1


def test_job_centre_follows_a_runner_to_the_end() -> None:
    centre = JobCenter()
    runner = TaskRunner()
    row = centre.track("استيراد ملف", runner)
    runner.start(count_steps(5, delay=0.001))
    assert runner.wait(5) is True
    create_app([]).processEvents()
    tracked = centre.row(row.job_id)
    assert tracked is not None
    assert tracked.state == "تم"


def test_job_centre_cancels_the_selected_job() -> None:
    centre = JobCenter()
    runner = TaskRunner()
    row = centre.track("مهمة طويلة", runner)
    runner.start(count_steps(400, delay=0.005))
    centre.tree.setCurrentItem(centre._items[row.job_id])
    assert centre.cancel_current() is True
    assert runner.wait(5) is True
    create_app([]).processEvents()
    assert centre.row(row.job_id).state == "أُلغي"


def test_home_offers_four_quick_actions() -> None:
    home = HomeScreen("مجموعة تجريبية")
    seen: list[str] = []
    home.action_chosen.connect(seen.append)
    assert len(home.buttons) == 4
    home.buttons["import"].click()
    assert seen == ["import"]


def test_home_empty_state_teaches_and_opens() -> None:
    home = HomeScreen("مجموعة تجريبية")
    seen: list[str] = []
    home.action_chosen.connect(seen.append)
    home.empty.action.click()
    assert seen == ["open"]
    home.show_empty(False)
    assert home.empty.isHidden()


def test_home_reports_the_project_state() -> None:
    home = HomeScreen("مجموعة تجريبية")
    home.set_project_state("يستورد", "info")
    assert home.project_state.text() == "يستورد"
    assert home.project_state.tone == "info"


def test_shell_tracks_a_job_through_the_window(window) -> None:
    runner = TaskRunner()
    row = window.shell.track_job("حساب المؤشرات", runner)
    assert row is not None
    assert [item.name for item in window.shell.jobs.rows] == ["حساب المؤشرات"]


def test_a_window_without_a_shell_is_unchanged() -> None:
    plain = main_window(model(), dataset_label="بدون شل", with_shell=False)
    assert plain.shell is None
    assert plain.tabs.count() == 1
    plain.close()


def payloads() -> list[dict]:
    """Two plain template payloads, as the library hands them over."""

    def design(title: str) -> dict:
        return {
            "version": 1,
            "cards": [{"mark": "column", "title": title, "span": 12, "row": 0, "column": 0}],
            "filters": [],
        }

    return [
        {
            "id": "monthly-close",
            "name": "الإقفال الشهري",
            "description": "أعمدة للإجماليات.",
            "persona": "محاسب قانوني",
            "tags": ["إقفال"],
            "design": design("الإجمالي"),
        },
        {
            "id": "sales-performance",
            "name": "أداء المبيعات",
            "description": "خط للنمو.",
            "persona": "مدير مبيعات",
            "tags": [],
            "design": design("النمو"),
        },
    ]


def test_the_gallery_builds_one_card_per_template() -> None:
    gallery = TemplateGallery(payloads())
    assert len(gallery.cards) == 2
    assert set(gallery.visible_ids()) == {"monthly-close", "sales-performance"}
    assert gallery.persona_names() == ["محاسب قانوني", "مدير مبيعات"]


def test_the_gallery_filters_by_persona() -> None:
    gallery = TemplateGallery(payloads())
    assert gallery.apply_filter("مدير مبيعات") == ["sales-performance"]
    assert gallery.apply_filter("كل الشخصيات") == ["monthly-close", "sales-performance"]


def test_choosing_a_template_announces_it() -> None:
    gallery = TemplateGallery(payloads())
    seen: list[dict] = []
    gallery.template_chosen.connect(seen.append)
    chosen = gallery.choose("monthly-close")
    assert chosen is not None
    assert seen[0]["name"] == "الإقفال الشهري"
    assert gallery.choose("لا-يوجد") is None


def test_a_window_with_templates_shows_the_gallery_tab() -> None:
    win = main_window(
        model(), dataset_label="مجموعة تجريبية", with_shell=True, templates=payloads()
    )
    assert win.shell.templates is not None
    titles = [win.tabs.tabText(index) for index in range(win.tabs.count())]
    assert "القوالب" in titles
    win.close()


def test_a_window_without_templates_has_no_gallery_tab() -> None:
    win = main_window(model(), dataset_label="مجموعة تجريبية", with_shell=True)
    assert win.shell.templates is None
    titles = [win.tabs.tabText(index) for index in range(win.tabs.count())]
    assert "القوالب" not in titles
    win.close()


def test_applying_a_template_without_a_designer_still_tells_the_user() -> None:
    win = main_window(
        model(), dataset_label="مجموعة تجريبية", with_shell=True, templates=payloads()
    )
    applied = win.shell.apply_template(payloads()[0])
    assert applied == 0
    assert win.shell.notifications.unread_count == 1
    win.close()


def preview_payload() -> dict:
    """A preview as the import service hands it over."""
    return {
        "kind": "csv",
        "source": "ledger.csv",
        "columns": ["البند", "المبلغ"],
        "rows": [["إيجار", 12000.0], ["رواتب", 85000.0]],
        "row_count": 2,
        "delimiter": ",",
        "sheet": None,
        "notes": ["الفاصل: ','"],
    }


def test_the_import_screen_shows_a_preview() -> None:
    screen = ImportScreen()
    screen.path_field.setText("/data/ledger.csv")
    screen.set_preview(preview_payload())
    assert screen.table.columnCount() == 2
    assert screen.table.rowCount() == 2
    assert screen.kind_badge.text() == "csv"
    assert screen.name_field.text() == "ledger"
    assert "2" in screen.notes.text()


def test_the_import_screen_refuses_a_missing_path() -> None:
    screen = ImportScreen()
    assert screen.request_preview() is None
    assert "مسار" in screen.status.text()
    assert screen.request_import() is None


def test_the_import_screen_announces_the_request() -> None:
    screen = ImportScreen()
    seen: list[tuple[str, str]] = []
    screen.import_requested.connect(lambda path, name: seen.append((path, name)))
    screen.path_field.setText("/data/ledger.csv")
    screen.name_field.setText("ledger")
    assert screen.request_import() == ("/data/ledger.csv", "ledger")
    assert seen == [("/data/ledger.csv", "ledger")]


def test_the_import_screen_reads_through_the_injected_previewer(tmp_path) -> None:
    target = tmp_path / "ledger.csv"
    target.write_text("البند,المبلغ\nإيجار,12000\n", encoding="utf-8")
    screen = ImportScreen(
        previewer=lambda path: preview(ImportRequest(Path(path), "ledger")).as_dict()
    )
    screen.path_field.setText(str(target))
    payload = screen.request_preview()
    assert payload is not None
    assert payload["columns"] == ["البند", "المبلغ"]
    assert screen.table.rowCount() == 1


def test_the_window_has_an_import_tab() -> None:
    win = main_window(model(), dataset_label="مجموعة تجريبية", with_shell=True)
    assert win.shell.import_screen is not None
    titles = [win.tabs.tabText(index) for index in range(win.tabs.count())]
    assert "استيراد" in titles
    win.close()


def test_an_import_request_loads_the_file_and_says_so(tmp_path: Path) -> None:
    """The button used to only announce itself; it has to load the file now."""
    data = tmp_path / "ledger.csv"
    data.write_text("a,b\n1,2\n3,4\n", encoding="utf-8")
    win = main_window(model(), dataset_label="مجموعة تجريبية", with_shell=True)
    win.shell.import_screen.path_field.setText(str(data))
    win.shell.import_screen.name_field.setText("ledger")
    win.shell.import_screen.request_import()
    win.shell.wait_for_load()
    assert win.grid.model().rowCount() == 2
    assert win.shell.notifications.unread_count >= 1
    assert "ledger.csv" in win.shell.notifications.notices[-1].text
    win.close()


def test_the_tour_walks_every_step_and_finishes() -> None:
    tour = GuidedTour()
    seen: list[str] = []
    done: list[bool] = []
    tour.step_changed.connect(seen.append)
    tour.finished.connect(lambda: done.append(True))
    assert tour.index == 0
    for _ in range(len(STEPS) - 1):
        tour.next_step()
    assert tour.index == len(STEPS) - 1
    assert seen[0] == STEPS[1].role
    assert seen[-1] == STEPS[-1].role
    tour.next_step()
    assert done == [True]


def test_the_tour_goes_back_and_stops_at_the_first() -> None:
    tour = GuidedTour()
    tour.next_step()
    assert tour.back() == STEPS[0].role
    assert tour.back() == STEPS[0].role


def test_the_tour_names_the_five_parts_of_the_screen() -> None:
    roles = [step.role for step in STEPS]
    assert roles == ["home", "search", "palette", "jobs", "notifications"]
    tour = GuidedTour()
    assert tour.title.text() == STEPS[0].title
    assert "1 من 5" in tour.counter.text()


def test_the_window_opens_the_tour_from_its_shortcut() -> None:
    win = main_window(model(), dataset_label="مجموعة تجريبية", with_shell=True)
    actions = {action.text(): action for action in collect_actions(win)}
    assert "الجولة التعريفية" in actions
    assert actions["الجولة التعريفية"].shortcut().toString() == "F1"
    tour = win.shell.start_tour()
    assert tour.isVisible() is False or tour.index == 0
    tour.finish()
    assert win.shell.notifications.unread_count >= 1
    win.close()
