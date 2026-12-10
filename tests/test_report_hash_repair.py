"""بناء التقرير على مشروع سجل نسخه هاش قديم: يتصلح، وميفتحش الفحص.

العيب اللي الملف ده بيقفله: نسخة اتسجل لها هاش المصدر (CSV) بدل هاش بايتات
الـArrow المخزّنة، فـ`omni report build` كان بيفشل على مشروع سليم برسالة إن
البايتات بتهش لرقم غير المسجّل. الحل مش إن المقارنة تتخطى: البايتات بتتحقق
من المخزن المعنون بالمحتوى، والصف الغلط بيتصحح لهاش البايتات الحقيقية.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pyarrow as pa
import pytest

from omni.reporting.project_report import build_from_version
from omni.reporting.provenance import file_sha256
from omni.storage.project import Project
from omni.storage.store import StoreError
from omni.storage.versioning import VersionError, table_to_ipc


def _project(tmp_path: Path) -> tuple[Project, pa.Table]:
    project = Project.create(tmp_path / "proj", "proj")
    project.versions.create_dataset("sales", dataset_id="sales")
    table = pa.table({"region": ["الجيزة", "القاهرة", "الجيزة"], "total": [10.0, 20.0, 30.0]})
    return project, table


def test_a_version_row_written_with_the_source_hash_is_repaired(tmp_path: Path) -> None:
    project, table = _project(tmp_path)
    version = project.commit_table("sales", table)
    # صف كما كتبه مسار قديم: هاش ملف الـCSV لا هاش البايتات المخزّنة.
    source_hash = hashlib.sha256(b"region,total\n").hexdigest()
    project.catalog.set_content_hash("sales", version.version, source_hash)
    stale = project.versions.history("sales")[-1]
    assert stale.content_hash == source_hash
    assert stale.content_hash != stale.object_key
    project.close()

    out = tmp_path / "out" / "report.json"
    built = build_from_version(tmp_path / "proj", "sales", out=out)
    payload = json.loads(out.read_text(encoding="utf-8"))

    # التقرير بيطلع، والهاش المطبوع هو هاش الملف اللي اتكتب جانبه.
    assert file_sha256(built["source"]) == built["content_hash"]
    assert payload["sources"][0]["sha256"] == built["content_hash"]
    assert built["repaired_versions"], "الصف القديم لازم يكون اتصلح"

    reopened = Project.open(tmp_path / "proj")
    fixed = reopened.versions.history("sales")[-1]
    assert fixed.content_hash == fixed.object_key
    reopened.close()


def test_committing_with_a_foreign_hash_is_refused(tmp_path: Path) -> None:
    project, table = _project(tmp_path)
    with pytest.raises(VersionError) as caught:
        project.commit_table(
            "sales", table, content_hash=hashlib.sha256(b"not the stored bytes").hexdigest()
        )
    assert "OMNI-STORE-067" in str(caught.value) or caught.value.code == "OMNI-STORE-067"
    project.close()


def test_the_committed_hash_describes_the_stored_bytes(tmp_path: Path) -> None:
    project, table = _project(tmp_path)
    version = project.commit_table("sales", table)
    assert version.content_hash == version.object_key
    assert version.object_key == hashlib.sha256(table_to_ipc(table)).hexdigest()
    project.close()


def test_a_corrupt_object_is_not_repaired(tmp_path: Path) -> None:
    """التصحيح بيمشي على البايتات السليمة بس؛ التلف بيرمي ومابيتغطاش."""
    project, table = _project(tmp_path)
    version = project.commit_table("sales", table)
    project.catalog.set_content_hash("sales", version.version, "0" * 64)
    path = project.store.path_for(version.object_key)
    data = bytearray(path.read_bytes())
    data[len(data) // 2] ^= 0xFF  # بايت في نص الحمولة
    path.write_bytes(bytes(data))
    # StoreError هو اللي بيرميه المخزن لما البايتات متتحققش: OMNI-STORE-005 (مفيش
    # كائن)، 006 (مفيش مفتاح)، 009 (الحمولة مش بتتفك). أي واحد فيهم معناه إن
    # الصف ما اتلمسش، وده اللي التست بيثبته.
    with pytest.raises(StoreError):
        project.versions.repair_content_hashes()
    project.close()


def test_the_cli_says_out_loud_when_it_repairs_a_row(tmp_path: Path) -> None:
    """تعديل صامت على سجل مخزّن ممنوع: الصلح بيتقال في مخرج الأمر."""
    from typer.testing import CliRunner  # noqa: PLC0415

    from omni.cli.main import app  # noqa: PLC0415

    project, table = _project(tmp_path)
    version = project.commit_table("sales", table)
    project.catalog.set_content_hash("sales", version.version, "1" * 64)
    project.close()

    result = CliRunner().invoke(
        app,
        [
            "report",
            "build",
            "--project",
            str(tmp_path / "proj"),
            "--dataset",
            "sales",
            "--out",
            str(tmp_path / "out" / "r.json"),
        ],
    )
    assert result.exit_code == 0, result.output
    said = result.output + (result.stderr if hasattr(result, "stderr") else "")
    assert "صحّحت سجل النسخة 1" in said
    assert "1" * 16 in said
