"""Putting an update in place: the swap, the rollback, and the version history.

The swap is a rename, so the test that matters is the one where the second rename
fails: the previous folder has already been moved aside, and the only acceptable
outcome is that it comes back and the history says so. ``apply_staged`` takes a
``mover`` for exactly this - a filesystem step that refuses, which is closer to a
real full disk than deleting a folder between two lines of code.
"""

from __future__ import annotations

import json
import shutil
from collections.abc import Callable
from pathlib import Path

import pytest

from commercial_packaging_support import make_app_archive, make_archive, manifest_for
from omni.commercial.state import UpdatePaths
from omni.commercial.updater import (
    Downloaded,
    InstallRecord,
    StagedUpdate,
    UpdateInstallError,
    UpdateIntegrityError,
    apply_pending,
    apply_staged,
    installed_state,
    mark_pending,
    pending_update,
    prune_backups,
    read_history,
    rollback_last,
    stage_update,
)


def _paths(tmp_path: Path) -> UpdatePaths:
    return UpdatePaths(tmp_path / "state").ensure()


def _target(tmp_path: Path) -> Path:
    target = tmp_path / "install" / "OmniAnalyzer"
    target.mkdir(parents=True)
    (target / "version.txt").write_text("0.1.0", encoding="utf-8")
    (target / "OmniAnalyzer.exe").write_bytes(b"old exe")
    return target


def _staged(tmp_path: Path, paths: UpdatePaths, version: str = "0.2.0") -> StagedUpdate:
    archive = make_app_archive(tmp_path / f"OmniAnalyzer-{version}.zip", version=version)
    manifest = manifest_for(archive, version=version)
    downloaded = Downloaded(path=archive, sha256=manifest.sha256, size=archive.stat().st_size)
    return stage_update(downloaded, manifest, paths.staging)


def _refusing_mover(calls: list[tuple[Path, Path]], fail_at: int) -> Callable[[Path, Path], None]:
    def move(source: Path, destination: Path) -> None:
        calls.append((source, destination))
        if len(calls) == fail_at:
            raise OSError("لا مساحة على القرص")
        source.rename(destination)

    return move


def test_a_staged_update_replaces_the_folder_and_is_recorded(tmp_path: Path) -> None:
    paths = _paths(tmp_path)
    target = _target(tmp_path)
    staged = _staged(tmp_path, paths)

    record = apply_staged(staged, target, paths=paths)

    assert record.result == "installed"
    assert record.version == "0.2.0"
    assert record.sha256 == staged.sha256
    assert (target / "version.txt").read_text(encoding="utf-8") == "0.2.0"
    assert (target / "OmniAnalyzer.exe").read_bytes() == b"MZ fake executable"
    assert installed_state(paths)["version"] == "0.2.0"
    assert [item.result for item in read_history(paths.history)] == ["installed"]
    assert Path(installed_state(paths)["backup"]).is_dir()


def test_a_failed_swap_puts_the_old_version_back(tmp_path: Path) -> None:
    paths = _paths(tmp_path)
    target = _target(tmp_path)
    staged = _staged(tmp_path, paths)
    calls: list[tuple[Path, Path]] = []

    with pytest.raises(UpdateInstallError) as caught:
        apply_staged(staged, target, paths=paths, mover=_refusing_mover(calls, fail_at=2))

    assert caught.value.rolled_back is True
    assert len(calls) == 3  # aside, in (failed), back
    assert (target / "version.txt").read_text(encoding="utf-8") == "0.1.0"
    assert (target / "OmniAnalyzer.exe").read_bytes() == b"old exe"
    history = read_history(paths.history)
    assert history[-1].result == "rolled-back"
    assert "لا مساحة" in history[-1].reason
    assert installed_state(paths) == {}


def test_a_swap_that_cannot_restore_says_where_the_old_copy_is(tmp_path: Path) -> None:
    paths = _paths(tmp_path)
    target = _target(tmp_path)
    staged = _staged(tmp_path, paths)

    def move(source: Path, destination: Path) -> None:
        if source == staged.root:
            raise OSError("مسار مقفول")
        if destination == target:
            raise OSError("مش ممكن الرجوع")
        source.rename(destination)

    with pytest.raises(UpdateInstallError) as caught:
        apply_staged(staged, target, paths=paths, mover=move)

    assert caught.value.rolled_back is False
    assert "محتاجة ترجع بإيد" in str(caught.value)


def test_an_archive_that_would_write_outside_the_folder_is_refused(tmp_path: Path) -> None:
    paths = _paths(tmp_path)
    archive = make_archive(tmp_path / "evil.zip", {"../escape.txt": b"boom", "ok.txt": b"ok"})
    manifest = manifest_for(archive)
    downloaded = Downloaded(path=archive, sha256=manifest.sha256, size=archive.stat().st_size)

    with pytest.raises(UpdateIntegrityError) as caught:
        stage_update(downloaded, manifest, paths.staging)

    assert "خارج مجلد التثبيت" in str(caught.value)
    assert not (tmp_path / "escape.txt").exists()


def test_an_archive_edited_after_it_was_downloaded_is_refused(tmp_path: Path) -> None:
    paths = _paths(tmp_path)
    archive = make_app_archive(tmp_path / "OmniAnalyzer-0.2.0.zip")
    manifest = manifest_for(archive)
    archive.write_bytes(archive.read_bytes() + b"tampered")
    downloaded = Downloaded(path=archive, sha256=manifest.sha256, size=archive.stat().st_size)

    with pytest.raises(UpdateIntegrityError) as caught:
        stage_update(downloaded, manifest, paths.staging)

    assert "بصمة الأرشيف اتغيّرت" in str(caught.value)


def test_an_empty_archive_is_refused(tmp_path: Path) -> None:
    paths = _paths(tmp_path)
    archive = make_archive(tmp_path / "empty.zip", {})
    manifest = manifest_for(archive)
    downloaded = Downloaded(path=archive, sha256=manifest.sha256, size=archive.stat().st_size)

    with pytest.raises(UpdateIntegrityError):
        stage_update(downloaded, manifest, paths.staging)


def test_a_pending_update_is_applied_on_the_next_start(tmp_path: Path) -> None:
    paths = _paths(tmp_path)
    target = _target(tmp_path)
    staged = _staged(tmp_path, paths)
    mark_pending(paths, staged, target)
    assert pending_update(paths)["version"] == "0.2.0"

    record = apply_pending(paths)

    assert record is not None
    assert record.result == "installed"
    assert (target / "version.txt").read_text(encoding="utf-8") == "0.2.0"
    assert pending_update(paths) is None


def test_nothing_pending_means_nothing_happens(tmp_path: Path) -> None:
    paths = _paths(tmp_path)
    assert apply_pending(paths) is None
    assert read_history(paths.history) == []


def test_a_pending_update_whose_staging_vanished_is_skipped(tmp_path: Path) -> None:
    paths = _paths(tmp_path)
    target = _target(tmp_path)
    staged = _staged(tmp_path, paths)
    mark_pending(paths, staged, target)
    shutil.rmtree(staged.root)

    record = apply_pending(paths)

    assert record is not None
    assert record.result == "skipped"
    assert pending_update(paths) is None
    assert (target / "version.txt").read_text(encoding="utf-8") == "0.1.0"


def test_going_back_to_the_previous_version(tmp_path: Path) -> None:
    paths = _paths(tmp_path)
    target = _target(tmp_path)
    apply_staged(_staged(tmp_path, paths, "0.2.0"), target, paths=paths)
    apply_staged(_staged(tmp_path, paths, "0.3.0"), target, paths=paths)
    assert (target / "version.txt").read_text(encoding="utf-8") == "0.3.0"

    record = rollback_last(paths, target)

    assert record.result == "rolled-back"
    assert record.version == "0.2.0"
    assert (target / "version.txt").read_text(encoding="utf-8") == "0.2.0"
    assert installed_state(paths)["version"] == "0.2.0"


def test_a_rollback_with_no_kept_copy_is_refused(tmp_path: Path) -> None:
    paths = _paths(tmp_path)
    target = _target(tmp_path)
    with pytest.raises(UpdateInstallError) as caught:
        rollback_last(paths, target)
    assert caught.value.rolled_back is False


def test_pruning_keeps_the_newest_backups(tmp_path: Path) -> None:
    paths = _paths(tmp_path)
    target = _target(tmp_path)
    for version in ("0.2.0", "0.3.0", "0.4.0"):
        apply_staged(_staged(tmp_path, paths, version), target, paths=paths)

    removed = prune_backups(paths, keep=1)

    assert len(removed) == 2
    assert len([item for item in paths.backups.iterdir() if item.is_dir()]) == 1


def test_the_users_data_folder_is_never_touched(tmp_path: Path) -> None:
    root = tmp_path / "state"
    paths = UpdatePaths(root).ensure()
    (root / "licence.json").write_text('{"kind": "licence"}', encoding="utf-8")
    projects = root / "projects" / "ledger"
    projects.mkdir(parents=True)
    (projects / "ledger.duckdb").write_bytes(b"precious rows")
    target = _target(tmp_path)

    apply_staged(_staged(tmp_path, paths, "0.2.0"), target, paths=paths)
    apply_staged(_staged(tmp_path, paths, "0.3.0"), target, paths=paths)
    rollback_last(paths, target)

    assert (root / "licence.json").read_text(encoding="utf-8") == '{"kind": "licence"}'
    assert (projects / "ledger.duckdb").read_bytes() == b"precious rows"


def test_the_history_is_json_lines_that_survive_a_reread(tmp_path: Path) -> None:
    paths = _paths(tmp_path)
    target = _target(tmp_path)
    apply_staged(_staged(tmp_path, paths), target, paths=paths)

    lines = paths.history.read_text(encoding="utf-8").splitlines()
    body = json.loads(lines[0])
    assert body["version"] == "0.2.0"
    assert body["result"] == "installed"
    assert InstallRecord.from_dict(body).version == "0.2.0"
    assert read_history(paths.history, limit=1)[0].result == "installed"


def test_a_history_line_that_cannot_be_read_does_not_hide_the_others(tmp_path: Path) -> None:
    paths = _paths(tmp_path)
    paths.history.write_text('{"version": "0.2.0", "result": "installed"}\nnot json\n', "utf-8")
    assert len(read_history(paths.history)) == 1
