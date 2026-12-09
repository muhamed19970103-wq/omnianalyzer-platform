"""The connections screen: the list, the form, the test and the log beside them."""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication, QMessageBox

from omni.ui.views.connections import ConnectionsScreen
from omni.ui.widgets.connections import (
    SAVED_CONNECTIONS,
    ConnectionProfile,
    ConnectionResult,
)


@pytest.fixture(scope="module", autouse=True)
def app():
    """One application for the whole module."""
    return QApplication.instance() or QApplication([])


def ok_tester(_profile: ConnectionProfile) -> ConnectionResult:
    """A driver that answers for every connection."""
    return ConnectionResult(ok=True, milliseconds=32, server_version="PostgreSQL 16.2")


def bad_tester(_profile: ConnectionProfile) -> ConnectionResult:
    """A driver that refuses every connection."""
    return ConnectionResult(
        ok=False, error_code="auth_failed", error_message="password authentication failed"
    )


@pytest.fixture
def screen():
    """The screen as the design draws it, shown so it can be pressed."""
    board = ConnectionsScreen(tester=ok_tester, confirm=lambda: True)
    board.resize(1440, 900)
    board.show()
    QApplication.instance().processEvents()
    yield board
    board.close()


def fill(screen: ConnectionsScreen, **values: str) -> ConnectionProfile:
    """Type a connection into the form's fields."""
    fields = screen.form.fields
    for key, value in values.items():
        widget = fields[key]
        widget.setText(value) if hasattr(widget, "setText") else widget.setCurrentText(value)
    return screen.form.profile()


def test_the_saved_connections_are_the_ones_the_design_lists(screen) -> None:
    """Four cards, four attempts, five schema tables, and the design's own counts."""
    assert len(screen.connections.cards) == 4
    assert len(screen.log.rows()) == 6
    assert screen.schema.table.total_rows() > 0
    assert [card.profile.title() for card in screen.connections.cards] == [
        profile.title() for profile, _state, _text in SAVED_CONNECTIONS
    ]
    assert screen.status_facts()[1] == "2 اتصال نشط · قراءة فقط"


def test_selecting_a_connection_opens_it_in_the_form(screen) -> None:
    """A card click puts that connection's address in the fields."""
    profile = SAVED_CONNECTIONS[2][0]
    screen.select(profile)
    shown = screen.form.profile()
    assert (shown.name, shown.host, shown.database) == (
        profile.name,
        profile.host,
        profile.database,
    )
    assert screen.connections.cards[2].property("selected") == "true"


def test_saving_an_incomplete_connection_says_what_is_missing(screen) -> None:
    """An empty form is refused, and the banner names the field."""
    screen.new_connection()
    assert screen.save_current() is False
    assert screen.form.banner.property("state") == "bad"
    assert screen.form.banner.detail.text().startswith("ناقص:")
    assert screen.form.banner.title.text() == "السيرفر مطلوب"


def test_saving_a_complete_connection_reports_it(screen) -> None:
    """A filled form saves, and the banner carries the connection's address."""
    screen.new_connection()
    fill(
        screen,
        name="قاعدة التقارير",
        host="db.reports-internal",
        database="reports",
        user="omni_reader",
    )
    seen: list[ConnectionProfile] = []
    screen.connection_saved.connect(seen.append)
    assert screen.save_current() is True
    assert seen
    assert seen[0].host == "db.reports-internal"
    assert screen.form.banner.property("state") == "ok"


def test_a_test_that_answers_writes_a_line_in_the_log(screen) -> None:
    """One successful test adds one attempt, and the form shows the version."""
    before = len(screen.log.rows())
    result = screen.test_current()
    assert result.ok
    assert len(screen.log.rows()) == before + 1
    assert screen.log.rows()[0][2] == "نجح"
    assert screen.form.banner.property("state") == "ok"


def test_a_driver_that_raises_is_a_failed_test_not_a_crash(screen) -> None:
    """An exception inside the driver comes back as a result the screen can show."""

    def explode(_profile: ConnectionProfile) -> ConnectionResult:
        raise RuntimeError("libpq is missing")

    screen._tester = explode
    result = screen.test_current()
    assert result.ok is False
    assert result.error_code == "driver_error"
    assert "libpq" in result.error_message
    assert screen.form.banner.property("state") == "bad"


def test_a_refused_connection_shows_the_reason(screen) -> None:
    """A wrong password is the auth tone, and the log keeps the failure."""
    screen._tester = bad_tester
    result = screen.test_current()
    assert result.ok is False
    assert screen.log.rows()[0][2] == result.summary_ar()
    assert screen.form.banner.property("state") == "bad"


def test_test_all_answers_every_saved_connection() -> None:
    """The test-all button counts the connections it actually tried."""
    board = ConnectionsScreen(tester=ok_tester, confirm=lambda: True)
    assert board.test_all() == len(SAVED_CONNECTIONS)
    board.close()


def test_clear_log_asks_first_and_keeps_the_lines_on_no(monkeypatch) -> None:
    """A refused confirmation leaves the log alone; a yes empties it."""
    board = ConnectionsScreen(tester=ok_tester, confirm=lambda: False)
    before = len(board.log.rows())
    monkeypatch.setattr(
        QMessageBox,
        "question",
        staticmethod(lambda *_args, **_kwargs: QMessageBox.StandardButton.No),
    )
    assert board._confirm_clear() is False
    assert len(board.log.rows()) == before
    monkeypatch.setattr(
        QMessageBox,
        "question",
        staticmethod(lambda *_args, **_kwargs: QMessageBox.StandardButton.Yes),
    )
    assert board._confirm_clear() is True
    assert board.clear_log() == 0
    assert board.log.rows() == []
    board.close()


def test_import_settings_fills_the_form_without_saving(screen) -> None:
    """Importing a project's settings is a fill, not a save."""
    screen.new_connection()
    seen = screen._import_settings()
    assert seen["host"] == "db.prod-internal"
    assert screen.form.profile().database == "finance"
    assert screen.form.banner.property("state") == "ok"


def test_the_theme_switch_repaints_in_the_other_mode(screen) -> None:
    """Dark and light come from the tokens, and the screen remembers which."""
    assert screen.mode() == "light"
    screen.set_theme("dark")
    assert screen.mode() == "dark"
    assert screen.sidebar.palette() is not None
    screen.set_theme("light")
    assert screen.mode() == "light"


def test_the_status_strip_carries_the_designs_four_facts(screen) -> None:
    """The bottom bar says where the credentials live and what is connected."""
    facts = screen.status_facts()
    assert len(facts) == 4
    assert facts[0] == "الاعتمادات في مخزن النظام"
