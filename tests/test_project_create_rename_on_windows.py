"""إنشاء المشروع على ويندوز: المجلد المؤقت بيتحوّل لمجلد المشروع.

البناء على ويندوز وقع في `PermissionError: [WinError 5] Access is denied:
….proj.creating-xxxx -> …/proj`. السبب إن إعادة تسمية مجلد على ويندوز بترفض
طول ما فيه مقبض مفتوح جواه — وكتالوج المشروع (SQLite + ملفات WAL) كان بالظبط
ده. الاختبارات دي بتثبت التلاتة: الكتالوج بيتقفل قبل النقل، النقل بيتعاد
بمحاولات لو ويندوز رفضه لحظيًا، والفشل الدائم بيتقال بعربية ويسيب مكان المشروع
فاضي.
"""

from __future__ import annotations

import time
from pathlib import Path

import pytest

from omni.storage import catalog as catalog_module
from omni.storage import project as project_module
from omni.storage.project import Project, ProjectError


def _create(root: Path) -> Project:
    return Project.create(root, "مشروع اختبار")


def test_the_catalog_is_closed_before_the_directory_moves(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """الكتالوج بيتقفل قبل إعادة التسمية — ده الشرط اللي ويندوز بيطلبه."""
    closed: list[str] = []
    real_close = catalog_module.Catalog.close

    def close(self: catalog_module.Catalog) -> None:
        closed.append(str(self.path))
        real_close(self)

    monkeypatch.setattr(catalog_module.Catalog, "close", close)

    seen: dict[str, bool] = {}
    real_replace = Path.replace

    def replace(self: Path, target: Path) -> Path:
        if self.is_dir():  # the move of the project directory, not a file write
            seen["closed_before_move"] = bool(closed)
        return real_replace(self, target)

    monkeypatch.setattr(Path, "replace", replace)

    project = _create(tmp_path / "proj")
    assert seen.get("closed_before_move") is True
    assert project.root == tmp_path / "proj"
    assert (tmp_path / "proj" / "catalog.db").is_file()


def test_a_refused_rename_is_retried_until_windows_lets_go(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """ويندوز بيرفض النقل لحظيًا (فيروسات/فهرس) — المحاولة بتتكرر وبتنجح."""
    monkeypatch.setattr(project_module, "MOVE_DELAY_SECONDS", 0.02)
    real_replace = Path.replace
    attempts: list[int] = []

    def replace(self: Path, target: Path) -> Path:
        if self.is_dir():
            attempts.append(1)
            if len(attempts) <= 3:
                raise PermissionError(13, "Access is denied")
        return real_replace(self, target)

    monkeypatch.setattr(Path, "replace", replace)

    started = time.monotonic()
    project = _create(tmp_path / "proj")
    elapsed = time.monotonic() - started

    assert len(attempts) == 4, "the retry did not happen the expected number of times"
    assert elapsed >= 0.02, "the retry did not wait between attempts"
    assert project.root.is_dir()
    # The catalog was reopened at the final path, so a dataset written after the
    # move is readable from a fresh open of the project.
    dataset_id = project.versions.create_dataset("sales")
    reopened = Project.open(tmp_path / "proj")
    row = reopened.catalog.dataset_row(dataset_id)
    assert row is not None
    assert row["name"] == "sales"


def test_a_lock_that_never_clears_is_reported_in_arabic_and_leaves_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """قفل حقيقي: رسالة عربية بكود، ومفيش مجلد نصف مبني في مكان المشروع."""
    monkeypatch.setattr(project_module, "MOVE_DELAY_SECONDS", 0.01)
    monkeypatch.setattr(project_module, "MOVE_ATTEMPTS", 3)
    real_replace = Path.replace

    def replace(self: Path, target: Path) -> Path:
        if self.is_dir():
            raise PermissionError(13, "Access is denied")
        return real_replace(self, target)

    monkeypatch.setattr(Path, "replace", replace)

    root = tmp_path / "proj"
    with pytest.raises(ProjectError) as caught:
        _create(root)

    assert caught.value.code == "OMNI-STORE-072"
    assert "مجلد المشروع" in caught.value.message
    assert not root.exists()
    assert not list(tmp_path.glob(".proj.creating-*")), "a half-built directory was left behind"
