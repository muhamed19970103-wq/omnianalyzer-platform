"""The project file: the review survives closing the program.

The reader opens a client's file, reviews it, decides, and closes the program.
Before this file existed, that evening's work went with the window. These tests
save a project, read it back, and then change the data file underneath it: a
project whose decisions land on a file that is no longer the file they were made
on is worse than no project at all, so the two choices are what gets tested.
"""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path
from typing import Any

import duckdb
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from omni.ui.app import create_app, main_window
from omni.ui.grid import DuckTableModel
from omni.ui.project_file import (
    Decision,
    ProjectFile,
    file_sha256,
    load_project,
    save_project,
    verify_source,
)
from omni.ui.shell.review_screen import ReviewDecision

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


@pytest.fixture(scope="module", autouse=True)
def qt_app() -> Any:
    """One QApplication for every test in this file."""
    return create_app([])


def _example_copy(tmp_path: Path) -> Path:
    """A real file from ``examples/``, copied so a test may change it."""
    target = tmp_path / "sales.csv"
    shutil.copyfile(EXAMPLES / "sales.csv", target)
    return target


def _window() -> Any:
    """A real window with a shell, holding one table of its own."""
    connection = duckdb.connect()
    connection.execute("CREATE TABLE src AS SELECT * FROM (VALUES (1, 'أ')) t(id, name)")
    return main_window(DuckTableModel(connection, "src"), dataset_label="قبل", with_shell=True)


def _project(source: Path) -> ProjectFile:
    """A project with one decision and one filter, saved against ``source``."""
    return ProjectFile(
        source=str(source),
        source_hash=file_sha256(source),
        dataset="مبيعات",
        theme="dark",
        decisions=[
            Decision(
                row=0,
                column="qty",
                reason="الكمية مسجلة مرتين في نفس الفاتورة",
                accepted=False,
                decided_at="2026-12-09T20:00:00+00:00",
                decided_by="muhamed",
            )
        ],
        filters={"region": "القاهرة"},
        chart={"dimension": "region", "measure": "qty", "aggregation": "sum"},
    )


# -- the file itself ----------------------------------------------------------


def test_a_project_round_trips_with_its_decisions_and_its_hash(tmp_path: Path) -> None:
    """What is saved is what is read back, and the file it belongs to is recorded."""
    source = _example_copy(tmp_path)
    target = tmp_path / "sales.omniproj.json"
    save_project(target, _project(source))

    loaded = load_project(target)
    assert loaded.source == str(source)
    assert loaded.source_hash == file_sha256(source)
    assert loaded.theme == "dark"
    assert loaded.filters == {"region": "القاهرة"}
    assert loaded.chart["dimension"] == "region"
    assert len(loaded.decisions) == 1
    assert loaded.decisions[0].reason == "الكمية مسجلة مرتين في نفس الفاتورة"
    assert loaded.decisions[0].decided_by == "muhamed"
    assert loaded.saved_at


def test_the_file_carries_an_audit_line_for_every_decision(tmp_path: Path) -> None:
    """The decisions are readable without this program, in the file's own words."""
    source = _example_copy(tmp_path)
    target = tmp_path / "audit.omniproj.json"
    save_project(target, _project(source))
    payload = json.loads(target.read_text(encoding="utf-8"))
    assert payload["format"] == 1
    assert [line["action"] for line in payload["audit"]] == ["review_decision"]
    assert payload["audit"][0]["accepted"] is False
    assert payload["audit"][0]["column"] == "qty"


def test_saving_leaves_no_half_written_file_behind(tmp_path: Path) -> None:
    """The write is one step, so a crash cannot leave a project cut in half."""
    source = _example_copy(tmp_path)
    target = tmp_path / "atomic.omniproj.json"
    save_project(target, _project(source))
    save_project(target, _project(source))
    assert sorted(path.name for path in tmp_path.glob("*.tmp")) == []
    assert load_project(target).decisions[0].column == "qty"


def test_a_file_that_is_not_a_project_is_refused_in_arabic(tmp_path: Path) -> None:
    """A wrong file is a sentence the reader can act on, not a traceback."""
    broken = tmp_path / "notes.omniproj.json"
    broken.write_text('{"format": 99}', encoding="utf-8")
    with pytest.raises(ValueError, match="مش ملف مشروع") as raised:
        load_project(broken)
    assert "مش ملف مشروع" in str(raised.value)


def test_the_hash_check_passes_on_the_same_bytes_and_fails_on_new_ones(tmp_path: Path) -> None:
    """The check that matters: the data file must be the file the decisions were made on."""
    source = _example_copy(tmp_path)
    project = _project(source)
    assert verify_source(project) == (True, "")

    with source.open("a", encoding="utf-8") as handle:
        handle.write("أسوان,2026-03,1,10.00\n")

    matches, message = verify_source(project)
    assert matches is False
    assert "اتغيّر" in message
    assert "sales.csv" in message


def test_a_missing_data_file_is_reported_by_name(tmp_path: Path) -> None:
    """A project whose file was deleted says so, and does not pretend to be current."""
    source = _example_copy(tmp_path)
    project = _project(source)
    source.unlink()
    matches, message = verify_source(project)
    assert matches is False
    assert "sales.csv" in message


# -- the window ---------------------------------------------------------------


def test_the_window_has_one_file_menu_with_save_and_open() -> None:
    """The menu the reader was missing: save, open, and Ctrl+S on save."""
    window = _window()
    menus = window.menuBar().actions()
    assert [action.text() for action in menus] == ["الملف"]
    items = window._project_menu.actions()
    assert [action.text() for action in items] == ["حفظ المشروع", "فتح مشروع"]
    assert items[0].shortcut().toString() == "Ctrl+S"


def test_saving_collects_the_open_file_the_decisions_and_the_filters(tmp_path: Path) -> None:
    """Saving writes the data file, its hash, the decisions and the dashboard view."""
    source = _example_copy(tmp_path)
    window = _window()
    shell = window.shell
    shell.load_path(source)
    shell.wait_for_load()
    shell.review_screen.restore(
        [
            ReviewDecision(
                row=1,
                column="qty",
                reason="الكمية مسجلة مرتين في نفس الفاتورة",
                accepted=False,
                decided_at="2026-12-09T20:10:00+00:00",
            )
        ]
    )
    shell.dashboard.filter_by("region", "القاهرة")

    target = shell.save_project(tmp_path / "work.omniproj.json")
    assert target is not None
    saved = load_project(target)
    assert saved.source == str(source)
    assert saved.source_hash == file_sha256(source)
    assert [decision.column for decision in saved.decisions] == ["qty"]
    assert saved.decisions[0].decided_by
    assert saved.filters == {"region": "القاهرة"}
    assert saved.chart == shell.dashboard.chart_state()
    assert saved.chart["dimension"]


def test_opening_a_matching_project_puts_the_decisions_back(tmp_path: Path) -> None:
    """The same file, unchanged: the decisions come back as records with their reasons."""
    source = _example_copy(tmp_path)
    target = tmp_path / "same.omniproj.json"
    save_project(target, _project(source))

    window = _window()
    shell = window.shell
    shell.load_path(source)
    shell.wait_for_load()
    assert shell.open_project(target) is True
    shell.wait_for_load()
    log = shell.review_screen.log()
    assert [entry.column for entry in log] == ["qty"]
    assert log[0].reason == "الكمية مسجلة مرتين في نفس الفاتورة"
    assert shell.dashboard.active_filters() == {"region": "القاهرة"}


def test_a_changed_data_file_links_nothing_and_offers_the_two_choices(
    tmp_path: Path, monkeypatch: Any
) -> None:
    """The file changed: no decision lands on a row, and the reader picks."""
    source = _example_copy(tmp_path)
    target = tmp_path / "changed.omniproj.json"
    save_project(target, _project(source))
    with source.open("a", encoding="utf-8") as handle:
        handle.write("أسوان,2026-03,1,10.00\n")

    window = _window()
    shell = window.shell
    shell.load_path(source)
    shell.wait_for_load()
    seen: list[str] = []
    asked: list[str] = []
    shell.changed_source.connect(seen.append)
    # The question is a dialog, and a test may not block on one: the answer is
    # recorded here and given back as "nothing chosen".
    monkeypatch.setattr(shell, "_ask_changed_source", lambda message: asked.append(message) or "")

    assert shell.open_project(target) is False
    assert shell.review_screen.log() == []
    assert len(seen) == 1
    assert "اتغيّر" in seen[0]
    assert len(asked) == 1
    assert "اتغيّر" in asked[0]


def test_reading_the_saved_decisions_shows_them_without_linking_them(tmp_path: Path) -> None:
    """The second choice: the decisions are on screen, and behind them nothing."""
    source = _example_copy(tmp_path)
    target = tmp_path / "readonly.omniproj.json"
    save_project(target, _project(source))
    with source.open("a", encoding="utf-8") as handle:
        handle.write("أسوان,2026-03,1,10.00\n")

    window = _window()
    shell = window.shell
    shell.load_path(source)
    shell.wait_for_load()
    assert shell.open_project(target, choice="read_only") is True
    assert shell.review_screen.log() == []
    saved = shell.review_screen.saved_lines()
    assert len(saved) == 1
    assert "qty" in saved[0]


def test_opening_the_changed_file_as_it_is_loads_it_without_the_old_decisions(
    tmp_path: Path,
) -> None:
    """The first choice: the new file opens, and the old decisions stay out of it."""
    source = _example_copy(tmp_path)
    target = tmp_path / "asis.omniproj.json"
    save_project(target, _project(source))
    with source.open("a", encoding="utf-8") as handle:
        handle.write("أسوان,2026-03,1,10.00\n")

    window = _window()
    shell = window.shell
    shell.load_path(source)
    shell.wait_for_load()
    assert shell.open_project(target, choice="as_is") is True
    shell.wait_for_load()
    assert shell.load_state.get("target") == Path(source)
    assert shell.review_screen.log() == []
    assert shell.dashboard.active_filters() == {}
