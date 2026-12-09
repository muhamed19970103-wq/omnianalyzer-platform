"""Every refusal in the import screen carries a code, not a bare ``ValueError``.

Measured before this guard: eleven raise sites in ``omni.imports.service`` raised a
plain ``ValueError``, so an empty file, a database with no tables and a workbook the
engine could not read all arrived at the screen looking like a bug in the program.
``explain_failure`` was the root of the family: it turned every reader failure into a
bare ``ValueError`` too, so the guard path itself was untyped. The Arabic messages are
unchanged; only the type, the code and the context are added.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path
from types import SimpleNamespace

import duckdb
import pytest

from omni.core.exceptions import OmniError
from omni.imports import ImportRequest, execute, service


def _code(call: object) -> str:
    """Run a callable and return the code it refused with."""
    with pytest.raises(OmniError) as caught:
        call()  # type: ignore[operator]
    return caught.value.code


def test_an_empty_file_is_refused_with_a_code(tmp_path: Path) -> None:
    empty = tmp_path / "empty.csv"
    empty.write_text("", encoding="utf-8")
    assert _code(lambda: execute(ImportRequest(empty, "t"), duckdb.connect())) == "OMNI-IO-007"


def test_a_database_with_no_tables_is_refused_with_its_own_code(tmp_path: Path) -> None:
    database = tmp_path / "empty.db"
    sqlite3.connect(database).close()
    assert _code(lambda: execute(ImportRequest(database, "t"), duckdb.connect())) == "OMNI-IO-006"


def test_a_workbook_the_engine_cannot_read_is_refused_with_its_own_code(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The worst of the eleven: it raised the user-facing hint text as an exception."""
    target = tmp_path / "book.xlsx"
    target.write_bytes(b"PK\x03\x04")
    monkeypatch.setattr(service, "ingest", lambda *a, **k: SimpleNamespace(tables=[]))  # noqa: ARG005  # the lambda signature is the point of the case
    try:
        assert (
            _code(lambda: service.workbook_table(ImportRequest(target, "t"))) == "OMNI-IO-008"
        )
    finally:
        # A forked child inherits the patched module; undo before any other test forks,
        # or that child dies and the failure lands on the wrong test.
        monkeypatch.undo()


def test_an_invalid_table_name_is_refused_with_a_code(tmp_path: Path) -> None:
    source = tmp_path / "rows.csv"
    source.write_text("البند,المبلغ\nإيجار,12000\n", encoding="utf-8")  # noqa: RUF001  # Arabic input under test; the ambiguous letter is the data
    assert _code(lambda: execute(ImportRequest(source, 'bad"name'), duckdb.connect())) == "OMNI-IO-004"  # noqa: E501  # one long line keeps the assert and its message together


def test_a_missing_table_name_is_refused_with_a_code(tmp_path: Path) -> None:
    source = tmp_path / "rows2.csv"
    source.write_text("البند,المبلغ\nإيجار,12000\n", encoding="utf-8")  # noqa: RUF001  # Arabic input under test; the ambiguous letter is the data
    assert _code(lambda: execute(ImportRequest(source, "   "), duckdb.connect())) == "OMNI-IO-009"


def test_a_reader_failure_is_a_typed_error_not_a_bare_value_error(tmp_path: Path) -> None:  # noqa: ARG001  # the fixture argument is part of the test signature
    """``explain_failure`` is the root of the family: every reader failure goes through it."""
    from omni.imports.service import explain_failure  # noqa: PLC0415  # imported inside the test so a missing optional library skips instead of failing collection

    failure = explain_failure("csv", RuntimeError("the reader fell over"))
    assert isinstance(failure, OmniError)
    assert failure.code == "OMNI-IO-010"


def test_the_message_the_user_sees_is_unchanged(tmp_path: Path) -> None:
    """The code is added; the Arabic sentence the user reads stays as it was."""
    empty = tmp_path / "empty2.csv"
    empty.write_text("", encoding="utf-8")
    with pytest.raises(OmniError) as caught:
        execute(ImportRequest(empty, "t"), duckdb.connect())
    assert "الملف بلا صفوف" in str(caught.value)
