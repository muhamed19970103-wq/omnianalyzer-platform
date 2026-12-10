"""The purge command as a script calls it: the plan first, then a typed name.

P21-51 ("delete this project and all its copies") had the library and the marker
test; what was missing was the command. These tests call the command the way a
script does and judge it by what is left on disk: nothing may be deleted before a
person types the project's name, and once they do, the exports go with it.
"""

from __future__ import annotations

import json
from pathlib import Path

from typer.testing import CliRunner

from omni.cli.main import app

runner = CliRunner()

MARKER = "SECRET-MARKER-9C1D"
PROJECT_NAME = "عميل أ"


def _write(path: Path, text: str = MARKER) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _project(root: Path, name: str = PROJECT_NAME) -> Path:
    """A project directory with the copies the format writes."""
    root.mkdir(parents=True, exist_ok=True)
    manifest = {"format_version": 1, "project_id": "proj:test", "name": name}
    _write(root / "manifest.json", json.dumps(manifest, ensure_ascii=False))
    _write(root / "journal.jsonl", "{}")
    _write(root / "catalog.db")
    _write(root / "objects" / "ab" / "object.bin")
    _write(root / "tmp" / "scratch.bin")
    _write(root / "keys" / "project.key")
    return root


def _markers_left(where: Path) -> list[Path]:
    """Every file under ``where`` whose bytes still contain the marker."""
    if not where.exists():
        return []
    return [
        path for path in where.rglob("*") if path.is_file() and MARKER.encode() in path.read_bytes()
    ]


def _said(result: object) -> str:
    """Everything the command printed, whichever stream it used."""
    return (getattr(result, "stdout", "") or "") + (getattr(result, "stderr", "") or "")


def test_the_plan_is_printed_and_nothing_is_deleted(tmp_path: Path) -> None:
    """Without --purge the command only says what it would delete."""
    root = _project(tmp_path / "client-a")
    exports = _write(tmp_path / "exports" / "report.xlsx").parent

    result = runner.invoke(app, ["project", "delete", str(root), "--exports", str(exports)])

    assert result.exit_code == 0, result.stdout
    assert str(root) in result.stdout
    assert str(exports) in result.stdout
    assert root.exists()
    assert _markers_left(root)


def test_purge_without_the_name_is_refused(tmp_path: Path) -> None:
    """--purge alone is not consent: the name has to be typed."""
    root = _project(tmp_path / "client-b")

    result = runner.invoke(app, ["project", "delete", str(root), "--purge"])

    assert result.exit_code == 2
    assert root.exists()
    assert "التأكيد" in result.stdout or "التأكيد" in (result.stderr or "")


def test_purge_with_the_wrong_name_is_refused(tmp_path: Path) -> None:
    """A name that is not the project's name does not confirm anything."""
    root = _project(tmp_path / "client-c")

    result = runner.invoke(
        app, ["project", "delete", str(root), "--purge", "--confirm", "اسم تاني"]
    )

    assert result.exit_code == 2
    assert root.exists()
    assert "التأكيد مطلوب" in _said(result)


def test_purge_with_the_name_deletes_the_project_and_the_named_copies(
    tmp_path: Path,
) -> None:
    """The marker is gone from the project and from the exports beside it."""
    root = _project(tmp_path / "client-d")
    exports = _write(tmp_path / "exports-d" / "report.xlsx").parent
    recent = tmp_path / "recent.json"
    recent.write_text(
        json.dumps([{"path": str(root)}, {"path": str(tmp_path / "other")}]),
        encoding="utf-8",
    )

    result = runner.invoke(
        app,
        [
            "project",
            "delete",
            str(root),
            "--purge",
            "--confirm",
            PROJECT_NAME,
            "--exports",
            str(exports),
            "--recent-projects",
            str(recent),
        ],
    )

    assert result.exit_code == 0, result.stdout
    assert not root.exists()
    assert _markers_left(exports) == []
    assert json.loads(recent.read_text(encoding="utf-8")) == [{"path": str(tmp_path / "other")}]
    report = json.loads(result.stdout[result.stdout.index("{") :])
    assert report["complete"] is True


def test_a_missing_project_is_refused(tmp_path: Path) -> None:
    """Nothing to purge is an error, not a quiet success.

    The name matches (a directory that is not there has no manifest to read), so
    the confirmation passes and the refusal has to come from the purge itself.
    """
    ghost = tmp_path / "ghost"
    result = runner.invoke(
        app,
        [
            "project",
            "delete",
            str(ghost),
            "--purge",
            "--confirm",
            ghost.name,
        ],
    )

    assert result.exit_code == 2
    assert "مرفوض" in _said(result)
    assert not ghost.exists()
