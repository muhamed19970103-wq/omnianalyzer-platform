"""The screens the user touches: the badges, the activation dialog, the update prompt.

Everything here runs offscreen. The window is a real ``QMainWindow`` (one test
uses the product's own ``MainWindow``), the dialogs are real dialogs, and the
clicks are real clicks, because the failure this guards against is the one the
first Windows build shipped: a control that looks right and does nothing.
"""

from __future__ import annotations

import dataclasses
import json
import os
from datetime import date
from pathlib import Path
from typing import Any

import duckdb
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QFileDialog, QMainWindow

from commercial_packaging_support import (
    KEY_ID,
    claims,
    make_app_archive,
    manifest_for,
    serve,
    signing_material,
)
from omni.commercial.activation import LicenceStatus, activate_from_key, encode_key, resolve_status
from omni.commercial.licence import TRIAL_DAYS
from omni.commercial.licence_ui import (
    ActivationDialog,
    HistoryDialog,
    LicenceBadge,
    UpdateDialog,
    UpdateWorker,
    VersionBadge,
)
from omni.commercial.state import UpdatePaths, licence_file
from omni.commercial.updater import (
    Downloaded,
    apply_pending,
    mark_pending,
    pending_update,
    read_history,
    stage_update,
)
from omni.commercial.updates import sign_manifest
from omni.commercial.wiring import CommercialContext, attach
from omni.licensing.mint import write_licence
from omni.ui.app import create_app, main_window
from omni.ui.grid import DuckTableModel

TODAY = date(2026, 12, 9)


@pytest.fixture(scope="module", autouse=True)
def qt_app() -> Any:
    """One QApplication for every test in this file, right to left like the product."""
    return create_app([])


def _root(tmp_path: Path) -> Path:
    root = tmp_path / "state"
    root.mkdir()
    return root


def _context(tmp_path: Path, *, version: str = "0.1.0", **extra: Any) -> CommercialContext:
    material = signing_material()
    return CommercialContext(
        version=version,
        root=_root(tmp_path),
        trusted=material.trusted,
        today=TODAY,
        **extra,
    )


def _licence_key() -> tuple[str, Any]:
    material = signing_material()
    return encode_key(claims(), material.private_pem, key_id=KEY_ID), material.trusted


def _signed_manifest(archive: Path, url: str) -> tuple[dict[str, Any], Any, Any]:
    material = signing_material()
    manifest = manifest_for(archive, url=url)
    document = sign_manifest(manifest, material.private_pem, key_id=KEY_ID)
    return document, manifest, material


# ---------------------------------------------------------------- the badges


def test_the_badge_shows_the_state_in_one_word_and_the_reason_on_hover() -> None:
    status = LicenceStatus(state="expired", message_ar="انتهى الترخيص في 2025-01-01")
    badge = LicenceBadge(status)

    assert badge.text() == "انتهى الترخيص"
    assert badge.property("tone") == "danger"
    assert "2025-01-01" in badge.toolTip()
    assert "حالة الترخيص" in badge.accessibleName()


def test_clicking_the_badge_is_a_request_to_activate() -> None:
    badge = LicenceBadge(LicenceStatus(state="missing", message_ar="مفيش ترخيص"))
    seen: list[int] = []
    badge.clicked.connect(lambda: seen.append(1))

    QTest.mouseClick(badge, Qt.MouseButton.LeftButton)

    assert seen == [1]


def test_the_version_badge_names_the_version_and_the_build() -> None:
    badge = VersionBadge("0.1.0", "8664905")
    assert badge.text() == "الإصدار 0.1.0"
    assert "8664905" in badge.toolTip()
    assert badge.accessibleName().startswith("إصدار البرنامج")


# --------------------------------------------------------- activation dialog


def test_the_activation_dialog_activates_from_a_pasted_key(tmp_path: Path) -> None:
    key, trusted = _licence_key()
    root = _root(tmp_path)
    dialog = ActivationDialog(
        status=resolve_status(root, trusted, today=TODAY),
        trusted=trusted,
        root=root,
        today=TODAY,
    )
    seen: list[Any] = []
    dialog.activated.connect(seen.append)

    dialog.key_input.setText(key)
    dialog.key_button.click()

    assert licence_file(root).is_file()
    assert seen
    assert seen[0].state == "valid"
    assert "سارٍ" in dialog.result_label.text()
    assert "ساري" in dialog.status_label.text()


def test_the_activation_dialog_refuses_a_key_that_does_not_verify(tmp_path: Path) -> None:
    _key, trusted = _licence_key()
    root = _root(tmp_path)
    dialog = ActivationDialog(
        status=resolve_status(root, trusted, today=TODAY),
        trusted=trusted,
        root=root,
        today=TODAY,
    )
    seen: list[Any] = []
    dialog.activated.connect(seen.append)

    dialog.key_input.setText("OMNI1.OMNI-TEST.abc.def")
    dialog.key_button.click()

    assert seen == []
    assert not licence_file(root).exists()
    assert "مش مقروء" in dialog.result_label.text()


def test_the_activation_dialog_reads_a_chosen_file(tmp_path: Path, monkeypatch: Any) -> None:
    material = signing_material()
    source = write_licence(tmp_path / "licence.json", claims(), material.private_pem, key_id=KEY_ID)
    root = _root(tmp_path)
    dialog = ActivationDialog(
        status=resolve_status(root, material.trusted, today=TODAY),
        trusted=material.trusted,
        root=root,
        today=TODAY,
    )
    monkeypatch.setattr(
        QFileDialog, "getOpenFileName", staticmethod(lambda *_a, **_k: (str(source), "ترخيص"))
    )

    dialog.choose_button.click()
    assert dialog.file_path == source
    assert str(source) in dialog.file_label.text()

    dialog.file_button.click()

    assert dialog.status.state == "valid"
    assert licence_file(root).is_file()


def test_the_dialog_without_a_file_says_which_step_is_missing(tmp_path: Path) -> None:
    _key, trusted = _licence_key()
    root = _root(tmp_path)
    dialog = ActivationDialog(
        status=resolve_status(root, trusted, today=TODAY),
        trusted=trusted,
        root=root,
        today=TODAY,
    )
    dialog.file_button.click()
    assert "اختار ملف" in dialog.result_label.text()


def test_the_trial_button_is_there_only_when_there_is_nothing_to_lose(tmp_path: Path) -> None:
    _key, trusted = _licence_key()
    root = _root(tmp_path)
    empty = ActivationDialog(
        status=resolve_status(root, trusted, today=TODAY),
        trusted=trusted,
        root=root,
        today=TODAY,
    )
    assert empty.trial_button.isVisibleTo(empty) is True

    empty.begin_trial()
    assert empty.status.state == "trial"
    assert str(TRIAL_DAYS) in empty.result_label.text()

    key, trusted = _licence_key()
    activate_from_key(key, root, trusted, today=TODAY)
    licensed = ActivationDialog(
        status=resolve_status(root, trusted, today=TODAY), trusted=trusted, root=root, today=TODAY
    )
    assert licensed.status.state == "valid"
    assert licensed.trial_button.isVisibleTo(licensed) is False


# ------------------------------------------------------------- the wiring


def test_attach_puts_both_badges_on_the_status_bar_and_a_menu_on_the_window(
    tmp_path: Path,
) -> None:
    context = _context(tmp_path)
    window = QMainWindow()

    ui = attach(window, context)

    widgets = window.statusBar().findChildren(LicenceBadge)
    versions = window.statusBar().findChildren(VersionBadge)
    assert len(widgets) == 1
    assert len(versions) == 1
    assert ui.badge is widgets[0]
    assert [action.text() for action in ui.menu.actions()] == [
        "تنشيط الترخيص…",
        "التحقق من التحديثات…",
        "سجل الإصدارات…",
    ]
    assert ui.status.state == "missing"


def test_the_badge_repaints_after_an_activation(tmp_path: Path) -> None:
    material = signing_material()
    context = CommercialContext(
        version="0.1.0", root=_root(tmp_path), trusted=material.trusted, today=TODAY
    )
    window = QMainWindow()
    ui = attach(window, context)
    assert ui.badge is not None

    key = encode_key(claims(), material.private_pem, key_id=KEY_ID)
    result = activate_from_key(key, context.state_dir(), context.keys(), today=TODAY)
    assert result.ok is True

    status = ui.refresh()

    assert status.state == "valid"
    assert ui.badge.text().startswith("ترخيص ساري")
    assert ui.badge.property("tone") == "success"


def test_an_expired_licence_opens_the_activation_screen_with_the_reason(
    tmp_path: Path,
) -> None:
    material = signing_material()

    root = _root(tmp_path)
    write_licence(
        licence_file(root),
        claims(issued=date(2024, 1, 1), expires=date(2025, 1, 1)),
        material.private_pem,
        key_id=KEY_ID,
    )
    window = QMainWindow()
    ui = attach(
        window,
        CommercialContext(version="0.1.0", root=root, trusted=material.trusted, today=TODAY),
    )

    said = ui.prompt_if_needed()

    assert said is True
    assert ui.activation_dialog is not None
    assert "للعرض فقط" in ui.activation_dialog.result_label.text()
    assert "للعرض فقط" in window.statusBar().currentMessage()


def test_a_licence_in_order_says_nothing_at_startup(tmp_path: Path) -> None:
    key, trusted = _licence_key()
    root = _root(tmp_path)
    activate_from_key(key, root, trusted, today=TODAY)
    window = QMainWindow()
    ui = attach(window, CommercialContext(version="0.1.0", root=root, trusted=trusted, today=TODAY))

    assert ui.prompt_if_needed() is False
    assert ui.activation_dialog is None


def test_the_real_main_window_carries_the_badges(tmp_path: Path) -> None:
    """The product's own window, not a stand-in: the badges land where they must."""
    connection = duckdb.connect()
    connection.execute("CREATE TABLE src AS SELECT 1 AS id, 'أ' AS name")
    window = main_window(
        DuckTableModel(connection, "src"), dataset_label="اختبار", with_shell=False
    )
    context = _context(tmp_path)

    ui = attach(window, context)

    assert window.statusBar().findChildren(LicenceBadge) == [ui.badge]
    assert window.statusBar().findChildren(VersionBadge) == [ui.version_badge]
    assert ui.version_badge is not None
    assert ui.version_badge.text() == "الإصدار 0.1.0"
    assert window.menuBar() is not None


# --------------------------------------------------------------- updates


def test_a_signed_release_is_offered_with_its_notes(tmp_path: Path) -> None:
    archive = make_app_archive(tmp_path / "OmniAnalyzer-0.2.0.zip")
    document, manifest, material = _signed_manifest(
        archive, "https://updates.example.invalid/app.zip"
    )
    manifest_path = tmp_path / "update.json"
    manifest_path.write_text(json.dumps(document, ensure_ascii=False), encoding="utf-8")
    window = QMainWindow()
    ui = attach(
        window,
        CommercialContext(
            version="0.1.0",
            root=_root(tmp_path),
            trusted=material.trusted,
            manifest=manifest_path,
            today=TODAY,
        ),
    )

    update = ui.check_updates()

    assert update.available is True
    assert ui.update_dialog is not None
    assert "0.2.0" in ui.update_dialog.headline.text()
    assert ui.update_dialog.notes.toPlainText() == manifest.notes_ar


def test_an_unsigned_or_edited_manifest_offers_nothing(tmp_path: Path) -> None:
    archive = make_app_archive(tmp_path / "OmniAnalyzer-0.2.0.zip")
    document, _manifest, material = _signed_manifest(
        archive, "https://updates.example.invalid/app.zip"
    )
    document["payload"]["version"] = "9.9.9"
    manifest_path = tmp_path / "update.json"
    manifest_path.write_text(json.dumps(document, ensure_ascii=False), encoding="utf-8")
    window = QMainWindow()
    ui = attach(
        window,
        CommercialContext(
            version="0.1.0",
            root=_root(tmp_path),
            trusted=material.trusted,
            manifest=manifest_path,
            today=TODAY,
        ),
    )

    update = ui.check_updates()

    assert update.available is False
    assert update.refused is True
    assert ui.update_dialog is None
    assert "اتعدّل" in window.statusBar().currentMessage()


def test_with_no_update_channel_the_check_says_so(tmp_path: Path) -> None:
    window = QMainWindow()
    ui = attach(window, _context(tmp_path))
    update = ui.check_updates()
    assert update.available is False
    assert "قناة تحديث" in update.message_ar


def test_the_update_worker_downloads_verifies_stages_and_marks_pending(tmp_path: Path) -> None:
    archive = make_app_archive(tmp_path / "OmniAnalyzer-0.2.0.zip")
    body = archive.read_bytes()
    paths = UpdatePaths(_root(tmp_path)).ensure()
    target = tmp_path / "install" / "OmniAnalyzer"
    target.mkdir(parents=True)
    (target / "version.txt").write_text("0.1.0", encoding="utf-8")

    with serve({"OmniAnalyzer-0.2.0.zip": body}) as server:
        manifest = manifest_for(archive, url=server.url(archive.name))
        worker = UpdateWorker(manifest, target=target, paths=paths)
        progress: list[tuple[int, int]] = []
        staged: list[Any] = []
        failures: list[str] = []
        worker.progressed.connect(lambda done, total: progress.append((done, total)))
        worker.succeeded.connect(staged.append)
        worker.failed.connect(failures.append)

        worker.run()

    assert failures == []
    assert staged
    assert staged[0].version == "0.2.0"
    assert progress[-1] == (len(body), len(body))
    assert pending_update(paths) is not None

    record = apply_pending(paths)

    assert record is not None
    assert record.result == "installed"
    assert (target / "version.txt").read_text(encoding="utf-8") == "0.2.0"
    assert [item.result for item in read_history(paths.history)] == ["installed"]


def test_the_update_worker_reports_a_digest_mismatch_instead_of_installing(tmp_path: Path) -> None:
    archive = make_app_archive(tmp_path / "OmniAnalyzer-0.2.0.zip")
    body = archive.read_bytes()
    paths = UpdatePaths(_root(tmp_path)).ensure()
    target = tmp_path / "install" / "OmniAnalyzer"
    target.mkdir(parents=True)

    with serve({"OmniAnalyzer-0.2.0.zip": body}) as server:
        manifest = dataclasses.replace(
            manifest_for(archive, url=server.url(archive.name)), sha256="0" * 64
        )
        worker = UpdateWorker(manifest, target=target, paths=paths)
        staged: list[Any] = []
        failures: list[str] = []
        worker.succeeded.connect(staged.append)
        worker.failed.connect(failures.append)

        worker.run()

    assert staged == []
    assert failures
    assert "بصمة" in failures[0]
    assert pending_update(paths) is None
    assert list(paths.downloads.iterdir()) == []


def test_the_update_dialog_follows_the_worker_and_says_what_happens_next(
    tmp_path: Path,
) -> None:
    archive = make_app_archive(tmp_path / "OmniAnalyzer-0.2.0.zip")
    manifest = manifest_for(archive)
    paths = UpdatePaths(_root(tmp_path)).ensure()
    dialog = UpdateDialog(manifest, target=tmp_path / "app", paths=paths)
    staged = _staged_like(tmp_path, paths, manifest)
    mark_pending(paths, staged, tmp_path / "app")

    dialog._on_progress(50, 100)
    assert dialog.progress.value() == 50
    dialog._on_staged(staged)
    assert dialog.progress.value() == 100
    assert "هيتثبّت لما تقفل" in dialog.status_label.text()

    dialog._on_failed("فشل التنزيل")
    assert dialog.status_label.text() == "فشل التنزيل"
    assert dialog.start_button.isEnabled() is True


def _staged_like(tmp_path: Path, paths: UpdatePaths, manifest: Any) -> Any:
    archive = tmp_path / manifest.file_name
    if not archive.is_file():
        make_app_archive(archive)
    downloaded = Downloaded(path=archive, sha256=manifest.sha256, size=archive.stat().st_size)
    return stage_update(downloaded, manifest, paths.staging)


def test_the_history_dialog_lists_what_happened(tmp_path: Path) -> None:
    paths = UpdatePaths(_root(tmp_path)).ensure()
    paths.history.write_text(
        json.dumps(
            {
                "version": "0.2.0",
                "previous": "0.1.0",
                "at": "20261209T090000Z",
                "result": "installed",
            }
        )
        + "\n",
        encoding="utf-8",
    )

    dialog = HistoryDialog(paths.history)

    assert "0.2.0" in dialog.body.toPlainText()
    assert "installed" in dialog.body.toPlainText()


def test_an_empty_history_says_so(tmp_path: Path) -> None:
    paths = UpdatePaths(_root(tmp_path)).ensure()
    assert "مفيش" in HistoryDialog(paths.history).body.toPlainText()
