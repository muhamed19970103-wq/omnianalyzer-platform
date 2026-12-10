"""مسار البثّ بيقفل ملفه المؤقت قبل ما المجلد يتمسح.

على ويندوز الفشل في مسح مجلد مؤقت بيطلع `PermissionError`، والـ`except Exception`
اللي حواليه كان بيترجمها لرسالة «تعذّر قراءة الملف النصي: الترميز غير قابل
للفك» — رسالة ترميز لعيب ملف مفتوح، وبتودّي القارئ في مكان غلط. الاختبار ده
بيثبت إن قارئ Arrow بيتقفل قبل خروج المجلد، وإن مسح المجلد لو فشل ما بيكسرش
الاستيراد.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import duckdb
import pyarrow as pa
import pytest

from omni.imports.service import ImportRequest, execute


class _Reader:
    """A stand-in for the Arrow stream reader that records its own close."""

    def __init__(self, batches: list[pa.RecordBatch]) -> None:
        self._batches = batches
        self.closed = False

    def __iter__(self) -> Any:
        return iter(self._batches)

    def close(self) -> None:
        self.closed = True


def test_the_arrow_reader_is_closed_before_the_folder_goes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """القارئ بيتقفل جوه `finally`، مش متروك لحظّ الحذف."""
    from omni.imports import service as service_module

    source = tmp_path / "rows.csv"
    source.write_text("a,b\n1,2\n3,4\n", encoding="utf-8")
    batches = [pa.record_batch({"a": [1, 3], "b": [2, 4]})]
    readers: list[_Reader] = []

    def open_stream(target: Any) -> _Reader:
        reader = _Reader(batches)
        readers.append(reader)
        return reader

    monkeypatch.setattr(service_module.pa.ipc, "open_stream", open_stream)

    connection = duckdb.connect()
    try:
        rows = execute(ImportRequest(source, "s"), connection, stream=True)
    finally:
        connection.close()

    assert rows == 2
    assert readers and readers[0].closed is True


def test_a_scratch_folder_that_will_not_delete_does_not_fail_the_import(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """ويندوز بيمنع حذف مجلد فيه مقبض: الاستيراد لازم ينجح برضه.

    المجلد المؤقت بيتنادى بـ`ignore_cleanup_errors=True`، وده اللي بيمنع فشل
    الحذف من إنه يطلع كفشل استيراد. الاختبار بيمنع الحذف بالطريقة اللي ويندوز
    بيمنعها بيها، وبيفشل لو العلم ده مش متمرر.
    """
    from omni.imports import service as service_module

    source = tmp_path / "rows.csv"
    source.write_text("a,b\n1,2\n3,4\n", encoding="utf-8")

    real_temporary = service_module.tempfile.TemporaryDirectory

    class WindowsTemporaryDirectory:
        """A TemporaryDirectory that cannot delete while a handle is open."""

        def __init__(self, *args: Any, **kwargs: Any) -> None:
            self.ignore_cleanup_errors = bool(kwargs.get("ignore_cleanup_errors", False))
            self._real = real_temporary(*args, **kwargs)

        def __enter__(self) -> str:
            return self._real.__enter__()

        def __exit__(self, *exc: Any) -> bool:
            self._real.__exit__(*exc)
            if not self.ignore_cleanup_errors:
                raise PermissionError(32, "The process cannot access the file")
            return False

    monkeypatch.setattr(service_module.tempfile, "TemporaryDirectory", WindowsTemporaryDirectory)

    connection = duckdb.connect()
    try:
        rows = execute(ImportRequest(source, "s"), connection, stream=True)
        assert connection.execute("SELECT count(*) FROM s").fetchone()[0] == 2
    finally:
        connection.close()
    assert rows == 2


def test_a_locked_file_is_not_reported_as_a_broken_encoding() -> None:
    """ملف مقفول ≠ ترميز غلط: الرسالتين مختلفتين والكود مختلف."""
    from omni.imports.service import explain_failure

    locked = explain_failure("csv", PermissionError(32, "The process cannot access the file"))
    broken = explain_failure(
        "csv", UnicodeDecodeError("utf-8", b"\xff", 0, 1, "invalid start byte")
    )

    assert locked.code == "OMNI-IO-016"
    assert "مفتوح في برنامج تاني" in locked.message
    assert locked.message != broken.message
    assert broken.code == "OMNI-IO-010"
    assert "الترميز" in broken.message


def test_a_windows_style_busy_error_takes_the_same_branch() -> None:
    """ويندوز بيرمي OSError بـwinerror 32 مش PermissionError دايمًا."""
    from omni.imports.service import explain_failure

    class Busy(OSError):
        winerror = 32

    answer = explain_failure("xlsx", Busy(32, "The process cannot access the file"))
    assert answer.code == "OMNI-IO-016"
    assert "مفتوح في برنامج تاني" in answer.message
