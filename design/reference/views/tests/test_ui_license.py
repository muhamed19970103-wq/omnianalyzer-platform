"""The licence screen: its state, its flags, activation, updates, support and demo."""

from __future__ import annotations

import os
from datetime import date

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication

from omni.ui.views.license import (
    ACTIVATED,
    BAD_SIGNATURE,
    DEMO_CHIP,
    SEATS_FULL,
    LicenseScreen,
)
from omni.ui.widgets.license import EDITION_FLAGS, LicenseInfo


@pytest.fixture(scope="module", autouse=True)
def app():
    """One application for the whole module."""
    return QApplication.instance() or QApplication([])


def activator_ok(_path: str) -> tuple[str, str]:
    """A licence file that this machine accepts."""
    return ACTIVATED, "الملف سليم"


def activator_bad(_path: str) -> tuple[str, str]:
    """A licence file whose signature does not hold."""
    return BAD_SIGNATURE, "signature mismatch"


def activator_full(_path: str) -> tuple[str, str]:
    """A licence file that would be the fourth seat on a three-seat licence."""
    return SEATS_FULL, "3/3"


def manifest(version: str = "2.1.0") -> dict[str, object]:
    """A signed manifest offering one release."""
    return {"version": version, "size_mb": 38, "highlights": ["Polars 1.18", "SAF-T 14g"]}


@pytest.fixture
def screen():
    """The screen as the design draws it, shown so it can be pressed."""
    board = LicenseScreen(
        activator=lambda _path: (ACTIVATED, "الملف سليم — اتقفل على البصمة"),
        manifest=manifest,
        installer=lambda _manifest: (True, "التوقيع مطابق"),
        packer=lambda: ("diag-2026-12-09.zip", "4.2 MB"),
        confirm=lambda _question: True,
    )
    board.resize(1440, 900)
    board.show()
    QApplication.instance().processEvents()
    yield board
    board.close()


def test_the_licence_card_carries_the_designs_six_facts(screen) -> None:
    """The card shows the state, the edition and the six labelled facts."""
    assert screen.info.state == "licensed"
    assert screen.state_chip.text() == "فعّال"
    assert screen.state_chip.property("tone") == "ok"
    assert len(screen.licence.values) == 6
    assert screen.licence.values["نوع الترخيص"].text() == "دائم · 3 مقاعد"


def test_the_flags_table_is_the_designs_seven_rows(screen) -> None:
    """Seven features, three editions, and this installation's own column marked."""
    assert screen.flags.table.rowCount() == len(EDITION_FLAGS)
    assert screen.flags.table.columnCount() == 4
    assert screen.flags.plan_column() == 2
    assert screen.flags.table.item(0, 1).text() == "✓"
    assert screen.flags.table.item(3, 1).text() == "—"


def test_a_trial_state_says_how_long_is_left(screen) -> None:
    """Switching to trial changes the word, the chip and the status strip."""
    info = screen.set_state("trial")
    assert info.state == "trial"
    assert screen.state_chip.text() == "تجربة"
    assert screen.state_chip.property("tone") == "warn"
    assert "الأجهزة" in screen.status_facts()[2]


def test_days_left_counts_from_the_support_date(screen) -> None:
    """The update window is a count of days, not a string."""
    assert screen.days_left(screen.info.support_until) == 0
    assert screen.days_left(date(2025, 12, 1)) > 0


def test_an_accepted_licence_file_moves_the_screen_to_licensed() -> None:
    """A file the activator accepts turns the licence on and names the file."""
    board = LicenseScreen(
        info=LicenseInfo(**{**LicenseInfo().__dict__, "state": "expired"}),
        activator=activator_ok,
    )
    assert board.info.state == "expired"
    code = board.activate("omni-license.lic")
    assert code == ACTIVATED
    assert board.info.state == "licensed"
    assert board.activation.banner.title.text() == "الملف سليم"
    assert board.activation.banner.property("state") == "ok"
    board.close()


def test_a_refused_licence_file_shows_the_reason() -> None:
    """A bad signature is refused with the design's own sentence."""
    board = LicenseScreen(activator=activator_bad)
    code = board.activate("forged.lic")
    assert code == BAD_SIGNATURE
    assert board.info.state == "licensed"  # a refusal changes nothing
    assert "مش موقّع" in board.activation.banner.title.text()
    assert board.activation.banner.property("state") == "bad"
    board.close()


def test_a_full_seat_list_is_its_own_refusal() -> None:
    """Seats full is not the same failure as a forged file."""
    board = LicenseScreen(activator=activator_full)
    assert board.activate("third.lic") == SEATS_FULL
    assert "مقعد" in board.activation.banner.title.text()
    board.close()


def test_no_manifest_leaves_the_screen_offline(screen) -> None:
    """An unreachable manifest says so instead of claiming the build is current."""
    screen._manifest = lambda: None
    assert screen.check_updates() == "offline"
    assert screen.update_chip.isVisible() is False
    assert "تعذّر" in screen.updates.last_check.text()


def test_a_newer_release_puts_the_chip_in_the_project_bar(screen) -> None:
    """A newer manifest fills the banner and shows the version chip."""
    assert screen.check_updates() == "available"
    assert screen.update_chip.isVisible() is True
    assert "2.1.0" in screen.update_chip.text()
    assert "2.1.0" in screen.updates.title.text()


def test_the_same_version_is_current_not_an_update() -> None:
    """The build's own version is not an update to install."""
    board = LicenseScreen(manifest=lambda: manifest("2.0.3"))
    assert board.check_updates() == "current"
    assert board.update_chip.isVisible() is False
    board.close()


def test_installing_a_signed_release_reports_installed(screen) -> None:
    """A verified manifest installs and the status strip says so."""
    assert screen.install_update() == "installed"
    assert "اتثبّت" in screen.updates.title.text()


def test_a_release_that_fails_its_signature_is_refused() -> None:
    """A tampered release is refused, never installed."""
    board = LicenseScreen(
        manifest=manifest, installer=lambda _manifest: (False, "التوقيع مش مطابق")
    )
    assert board.install_update() == "refused"
    assert board.updates.title.text() == "التوقيع مش مطابق"
    assert board.updates.banner.isHidden() is False
    assert board.updates.install.isHidden() is True
    board.close()


def test_a_support_pack_reports_its_name_and_size(screen) -> None:
    """Building the pack names the zip it wrote."""
    assert screen.build_support() == "built"
    shown = screen.support.last.text()
    assert "diag-2026-12-09.zip" in shown
    assert "4.2 MB" in shown


def test_a_packer_that_cannot_write_shows_the_error() -> None:
    """A disk that refuses the zip is an error line, not a crash."""

    def refuse() -> tuple[str, str]:
        raise OSError("read-only file system")

    board = LicenseScreen(packer=refuse)
    assert board.build_support() == "error"
    assert "read-only" in board.support.note.text()
    assert board.support.note.property("tone") == "bad"
    board.close()


def test_demo_mode_asks_first_and_stays_off_when_refused() -> None:
    """A refused confirmation leaves demo mode off and the chip unchanged."""
    board = LicenseScreen(confirm=lambda _question: False)
    assert board.set_demo(True) is False
    assert board.demo_on() is False
    assert board.demo_chip.text() == DEMO_CHIP
    board.close()


def test_demo_mode_turns_on_and_off(screen) -> None:
    """An accepted confirmation turns it on, and off again."""
    assert screen.set_demo(True) is True
    assert screen.demo_on() is True
    assert "مفعّل" in screen.demo_chip.text()
    assert screen.set_demo(False) is False
    assert screen.demo_on() is False


def test_the_fingerprint_goes_to_the_clipboard(screen) -> None:
    """The copy button puts the fingerprint on the clipboard and hands it back."""
    fingerprint = screen.copy_fingerprint()
    assert fingerprint == screen.info.machine_fingerprint
    assert QApplication.instance().clipboard().text() == fingerprint


def test_the_theme_switch_repaints_in_the_other_mode(screen) -> None:
    """Dark and light come from the tokens, and the flags follow."""
    assert screen.mode() == "light"
    screen.set_theme("dark")
    assert screen.mode() == "dark"
    assert screen.flags.mode == "dark"
    screen.set_theme("light")
    assert screen.flags.mode == "light"


def test_the_status_strip_carries_the_designs_four_facts(screen) -> None:
    """The bottom bar says the check is local and how many seats are used."""
    facts = screen.status_facts()
    assert len(facts) == 4
    assert facts[0] == "التحقق محلي — مفيش اتصال مطلوب"
    assert facts[2] == "الأجهزة 2 من 3"
