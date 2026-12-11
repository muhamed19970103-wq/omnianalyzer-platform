"""A report built from a committed version, and the hash that makes it checkable.

The claim under test is narrow and load-bearing: every figure in the report was
computed from bytes that hash to the hash the report prints, and those bytes are
on disk beside it. Editing them afterwards breaks the report's own check.
"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pyarrow as pa
import pytest
from pyarrow import ipc
from typer.testing import CliRunner

import omni.reporting.project_report as module
from omni.cli.main import app
from omni.reporting.model import ReportError
from omni.reporting.project_report import SOURCE_ID, build_from_version, load_report
from omni.reporting.provenance import ProvenanceError, file_sha256
from omni.storage.project import Project

runner = CliRunner()


@pytest.fixture
def project(tmp_path: Path) -> tuple[Path, str]:
    """A project with two committed versions of one dataset."""
    root = tmp_path / "proj"
    opened = Project.create(root, "تقرير")
    dataset_id = opened.versions.create_dataset("مبيعات", dataset_id="sales")
    opened.commit_table(
        dataset_id, pa.table({"region": ["القاهرة", "الجيزة", "القاهرة"], "qty": [10, 4, 6]})
    )
    opened.commit_table(
        dataset_id,
        pa.table({"region": ["القاهرة", "الجيزة", "القاهرة", "أسوان"], "qty": [10, 4, 6, 2]}),
    )
    return root, dataset_id


def test_the_newest_version_is_the_one_reported(project: tuple[Path, str], tmp_path: Path) -> None:
    """The figures are the newest version's, and the appendix names its hash."""
    root, dataset_id = project
    out = tmp_path / "reports" / "report.json"
    built = build_from_version(root, dataset_id, out=out)
    assert built["version"] == 2
    assert built["numbers"] == 5
    exported = Path(built["source"])
    assert exported.is_file()
    assert file_sha256(exported) == built["content_hash"]
    payload = json.loads(out.read_text(encoding="utf-8"))
    assert payload["sources"][0]["source_id"] == SOURCE_ID
    assert payload["sources"][0]["sha256"] == built["content_hash"]
    assert payload["dataset"]["version"] == 2
    figures = payload["sections"][0]["blocks"][1]["rows"]
    assert figures[0][0]["value"] == "4"


def test_an_older_version_can_be_reported_by_number(
    project: tuple[Path, str], tmp_path: Path
) -> None:
    """Version 1 reports its own rows and its own hash, not the newest."""
    root, dataset_id = project
    latest = build_from_version(root, dataset_id, out=tmp_path / "latest" / "r.json")
    older = build_from_version(root, dataset_id, out=tmp_path / "older" / "r.json", version=1)
    assert older["version"] == 1
    assert older["content_hash"] != latest["content_hash"]
    payload = json.loads(Path(older["report"]).read_text(encoding="utf-8"))
    assert payload["sections"][0]["blocks"][1]["rows"][0][0]["value"] == "3"


def test_editing_the_exported_bytes_breaks_the_reports_own_check(
    project: tuple[Path, str], tmp_path: Path
) -> None:
    """The hash in the appendix is a check, not a decoration."""
    root, dataset_id = project
    built = build_from_version(root, dataset_id, out=tmp_path / "r.json")
    exported = Path(built["source"])
    reloaded = load_report(built["report"])
    assert reloaded.index.verify_all()
    exported.write_bytes(exported.read_bytes() + b"tampered")
    with pytest.raises(ProvenanceError):
        load_report(built["report"]).index.verify_all()


def test_a_version_that_does_not_exist_is_named(project: tuple[Path, str], tmp_path: Path) -> None:
    """Asking for version 9 of a dataset with two versions says what exists."""
    root, dataset_id = project
    with pytest.raises(ReportError, match="مفيش نسخة 9"):
        build_from_version(root, dataset_id, out=tmp_path / "r.json", version=9)
    with pytest.raises(ReportError, match="مفيهاش أي نسخة"):
        build_from_version(root, "nothing", out=tmp_path / "r.json")


def test_the_cli_builds_the_same_report(project: tuple[Path, str], tmp_path: Path) -> None:
    """``omni report build`` is the same call a script makes."""
    root, dataset_id = project
    out = tmp_path / "cli" / "report.json"
    result = runner.invoke(
        app,
        [
            "report",
            "build",
            "--project",
            str(root),
            "--dataset",
            dataset_id,
            "--out",
            str(out),
            "--title-ar",
            "تقرير المبيعات",
        ],
    )
    assert result.exit_code == 0, result.output
    built = json.loads(result.stdout)
    assert built["version"] == 2
    assert out.is_file()
    payload = json.loads(out.read_text(encoding="utf-8"))
    assert payload["title_ar"] == "تقرير المبيعات"
    assert file_sha256(Path(built["source"])) == built["content_hash"]


def test_a_report_from_a_real_file_in_examples(tmp_path: Path) -> None:
    """The same build, from a file that ships with the program, not a fixture."""
    source = Path(__file__).resolve().parents[1] / "examples" / "sales.csv"
    frame = pd.read_csv(source)
    root = tmp_path / "real"
    opened = Project.create(root, "تقرير")
    dataset_id = opened.versions.create_dataset("مبيعات", dataset_id="sales")
    opened.commit_table(dataset_id, pa.Table.from_pandas(frame, preserve_index=False))
    built = build_from_version(root, dataset_id, out=tmp_path / "real" / "report.json")
    assert built["numbers"] == len(frame)
    exported = Path(built["source"])
    assert file_sha256(exported) == built["content_hash"]
    payload = json.loads(Path(built["report"]).read_text(encoding="utf-8"))
    assert payload["sources"][0]["sha256"] == built["content_hash"]
    figures = payload["sections"][0]["blocks"][1]["rows"]
    # Every figure is a number read off the file itself: the row count, the number
    # of columns, and the total of the one measure column the file carries.
    assert [row[0]["value"] for row in figures[:2]] == [str(len(frame)), str(frame.shape[1])]
    # The bytes the report hashes hold the file's own rows, not a summary of them.
    with ipc.open_file(exported) as reader:
        exported_rows = reader.read_all()
    assert exported_rows.num_rows == len(frame)
    assert exported_rows.column_names == list(frame.columns)


def test_the_project_is_closed_on_the_way_out(
    project: tuple[Path, str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """المشروع بيتقفل بعد التقرير — على ويندوز الكونكشن المفتوح بيقفل catalog.db.

    الرن 48855195281 وقع بـ`PermissionError [WinError 32]` على `catalog.db` لأن
    `Project.open` كان بيتنادى من غير `close`. التست بيراقب النداء نفسه، فبيسقط
    على لينكس كمان لو القفل اترجع تاني.
    """
    root, dataset_id = project
    closed: list[str] = []
    real_open = Project.open

    class Watched:
        """The project, with the close recorded."""

        def __init__(self, opened: Project) -> None:
            self._opened = opened

        def __getattr__(self, name: str) -> object:
            return getattr(self._opened, name)

        def close(self) -> None:
            closed.append("closed")
            self._opened.close()

    def watched_open(where: Path) -> Watched:
        return Watched(real_open(where))

    monkeypatch.setattr(module.Project, "open", staticmethod(watched_open))
    build_from_version(root, dataset_id, out=tmp_path / "report.json")
    assert closed == ["closed"]

    closed.clear()
    with pytest.raises(ReportError):
        build_from_version(root, "no-such-dataset", out=tmp_path / "other.json")
    assert closed == ["closed"], "the project stayed open on the failing path"
