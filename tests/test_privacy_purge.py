"""Deleting a project and every copy: the marker test the ADR asks for.

One marker string is written into each place a project leaves something behind,
the purge runs, and then the whole tree is searched for the marker. A deletion
that leaves the marker in an export folder is the failure this file exists to
catch, and it is invisible to a test that only checks that the project directory
is gone.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from omni.security.purge import (
    MANIFEST_NAME,
    PurgeRefusedError,
    PurgeRequest,
    purge,
)

MARKER = "SECRET-MARKER-4F2B"


def _write(path: Path, text: str = MARKER) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _project(root: Path) -> Path:
    """A project directory with the copies the format actually writes."""
    root.mkdir(parents=True, exist_ok=True)
    _write(root / MANIFEST_NAME, '{"format_version": 1}')
    _write(root / "journal.jsonl", "{}")
    _write(root / "catalog.db", MARKER)
    _write(root / "objects" / "ab" / "object.bin")
    _write(root / "tmp" / "scratch.bin")
    _write(root / "keys" / "project.key")
    return root


def _markers_left(where: Path) -> list[Path]:
    """Every file under ``where`` whose bytes contain the marker."""
    if not where.exists():
        return []
    return [
        path for path in where.rglob("*") if path.is_file() and MARKER.encode() in path.read_bytes()
    ]


def test_purge_removes_the_project_and_every_named_copy(tmp_path: Path) -> None:
    """The marker is gone from the project, the exports, the logs and the cache."""
    root = _project(tmp_path / "client-a")
    exports = _write(tmp_path / "exports" / "report.xlsx").parent
    logs = _write(tmp_path / "logs" / "app.log").parent
    dumps = _write(tmp_path / "crashes" / "dump.dmp").parent
    cache = _write(tmp_path / "cache" / "thumb.png").parent
    recent = tmp_path / "recent.json"
    recent.write_text(
        json.dumps([{"path": str(root)}, {"path": str(tmp_path / "other-project")}]),
        encoding="utf-8",
    )

    report = purge(
        PurgeRequest(
            project_root=root,
            extra_paths=(exports, logs, dumps, cache),
            recent_projects_file=recent,
        )
    )

    assert report.complete
    assert not root.exists()
    for place in (root, exports, logs, dumps, cache):
        assert _markers_left(place) == []
    assert report.recent_entries_removed == 1
    remaining = json.loads(recent.read_text(encoding="utf-8"))
    assert remaining == [{"path": str(tmp_path / "other-project")}]
    assert len(report.removed) == 5


def test_a_symlink_inside_the_project_is_removed_but_never_followed(tmp_path: Path) -> None:
    """The link goes with the project; the folder it points at is untouched."""
    root = _project(tmp_path / "client-b")
    outside = _write(tmp_path / "elsewhere" / "precious.txt").parent
    (root / "link-to-outside").symlink_to(outside, target_is_directory=True)

    purge(PurgeRequest(project_root=root))

    assert not root.exists()
    assert (outside / "precious.txt").read_text(encoding="utf-8") == MARKER


def test_a_symlinked_extra_path_is_kept_and_reported(tmp_path: Path) -> None:
    """An export folder reached through a link is refused, not walked into."""
    root = _project(tmp_path / "client-b2")
    outside = _write(tmp_path / "elsewhere2" / "precious.txt").parent
    link = tmp_path / "exports-link"
    link.symlink_to(outside, target_is_directory=True)

    report = purge(PurgeRequest(project_root=root, extra_paths=(link,)))

    assert (outside / "precious.txt").exists()
    assert any("رابط رمزي" in reason for _, reason in report.kept)
    assert not report.complete


def test_a_missing_extra_path_is_reported_not_ignored(tmp_path: Path) -> None:
    """An export folder that is not there is said so, not silently counted."""
    root = _project(tmp_path / "client-c")
    missing = tmp_path / "never-existed"
    report = purge(PurgeRequest(project_root=root, extra_paths=(missing,)))
    assert str(missing) in report.missing


def test_a_system_directory_is_refused() -> None:
    """A system directory is a mistake, not a project."""
    with pytest.raises(PurgeRefusedError) as caught:
        purge(PurgeRequest(project_root=Path("/usr"), force=True))
    assert caught.value.code == "OMNI-SEC-030"


def test_a_home_directory_is_refused() -> None:
    """The user's home is never a purge target."""
    with pytest.raises(PurgeRefusedError):
        purge(PurgeRequest(project_root=Path.home(), force=True))


def test_a_directory_without_a_manifest_is_refused_unless_forced(tmp_path: Path) -> None:
    """A folder that is not a project is not deleted by accident."""
    plain = tmp_path / "not-a-project"
    _write(plain / "notes.txt")
    with pytest.raises(PurgeRefusedError):
        purge(PurgeRequest(project_root=plain))
    assert (plain / "notes.txt").exists()

    purge(PurgeRequest(project_root=plain, force=True))
    assert not plain.exists()


def test_a_missing_project_is_refused(tmp_path: Path) -> None:
    """Purging something that is not there is an error, not a success."""
    with pytest.raises(PurgeRefusedError):
        purge(PurgeRequest(project_root=tmp_path / "ghost"))


def test_the_report_serialises_for_a_screen(tmp_path: Path) -> None:
    """The report is JSON-ready, with the reason beside everything kept."""
    root = _project(tmp_path / "client-d")
    outside = _write(tmp_path / "keep" / "file.txt").parent
    link = tmp_path / "exports-link-d"
    link.symlink_to(outside, target_is_directory=True)

    payload = purge(PurgeRequest(project_root=root, extra_paths=(link,))).to_dict()

    assert payload["complete"] is False
    assert payload["kept"][0]["reason"]
    assert isinstance(payload["removed"], list)
