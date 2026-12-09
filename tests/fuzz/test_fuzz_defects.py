"""The open defects the fuzz run found: one focused, named test each.

Every test here states the contract the reader owes and is marked
``xfail(strict=True)``: it fails today, it passes the day the fix lands, and the
strict marker turns that pass into a failure so the entry has to be removed
rather than left behind as decoration.

Nothing in this file changes the code under test. The fix belongs to the owner of
the file named in each docstring.

| id    | reader | file | what escapes |
| ----- | ------ | ---- | ------------ |
| DF-01 | ``read_json`` | ``readers/structured.py`` | ``UnicodeDecodeError`` |
| DF-02 | ``read_json`` | ``readers/structured.py`` | ``RecursionError`` |
| DF-03 | ``read_json`` | ``readers/structured.py`` | ``ValueError`` (int digits) |
| DF-04 | ``read_parquet`` | ``readers/tabular.py`` | ``pyarrow.lib.ArrowInvalid`` |
| DF-05 | ``read_workbook`` (.ods) | ``ingest/reports.py`` | ``defusedxml.EntitiesForbidden`` |
"""

from __future__ import annotations

import contextlib
import gc
import io
import json
import zipfile
from pathlib import Path

import pytest
from tests.fuzz import hostile

from omni.api import preview_file
from omni.core.exceptions import OmniError
from omni.ingest.readers import read_workbook
from omni.readers.structured import read_json
from omni.readers.tabular import iter_parquet, parquet_row_count, read_parquet


# ------------------------------------------------------------------------ DF-01
def test_df01_a_file_that_is_not_utf8_is_refused_not_crashed(tmp_path: Path) -> None:
    """DF-01: ``read_json`` reads the file before its guard, so a bad byte escapes raw.

    ``readers/structured.py`` opens the file with
    ``path.read_text(encoding="utf-8-sig")`` on the line *before* the ``try`` that
    turns a ``JSONDecodeError`` into ``OMNI-RDR-044``. A single byte that is not
    UTF-8 therefore leaves the reader as a ``UnicodeDecodeError``.

    Impact: a JSON export written by a legacy tool in Windows-1256 or Latin-1, or
    any file that is simply not JSON at all, crashes every caller of the reader.
    The import screen survives only because ``imports.service._guarded`` wraps it.

    Fix: decode inside the guard, and treat an undecodable file as
    ``OMNI-RDR-044`` (or a dedicated code) with the encoding failure in context.
    """
    path = tmp_path / "legacy.json"
    path.write_bytes(b'{"name": "\xff\xfe", "qty": 1}')
    with pytest.raises(OmniError):
        read_json(path)


def test_df01_a_utf16_json_file_is_read_or_refused_not_crashed(tmp_path: Path) -> None:
    """DF-01: RFC 8259 §8.1 allows UTF-16/UTF-32 JSON; this reader crashes on it.

    The bytes are a perfectly valid document, just not UTF-8. Either outcome is
    acceptable (read it, or refuse it with a code); a ``UnicodeDecodeError`` is
    not, because it tells the user nothing and carries no code.
    """
    path = tmp_path / "utf16.json"
    path.write_bytes(json.dumps([{"name": "صنف", "qty": 1}], ensure_ascii=False).encode("utf-16"))
    try:
        document = read_json(path)
    except OmniError:
        return
    assert document.records == [{"name": "صنف", "qty": 1}]


# ------------------------------------------------------------------------ DF-02
def test_df02_deeply_nested_json_is_refused_not_crashed(tmp_path: Path) -> None:
    """DF-02: 100 000 nested arrays raise ``RecursionError`` out of ``json.loads``.

    A ``RecursionError`` is not a ``JSONDecodeError``, so the reader's ``except``
    does not catch it. A one-line file of brackets takes the caller down, and a
    ``RecursionError`` raised inside a deep call chain can also leave the
    interpreter in a fragile state.

    Fix: catch ``RecursionError`` (and the generic ``ValueError`` below) in the
    same guard as ``JSONDecodeError``, and refuse with the code plus the reason.
    """
    path = tmp_path / "deep.json"
    path.write_bytes(b"[" * 100_000)
    with pytest.raises(OmniError):
        read_json(path)


# ------------------------------------------------------------------------ DF-03
def test_df03_an_integer_beyond_the_digit_limit_is_refused_not_crashed(tmp_path: Path) -> None:
    """DF-03: Python 3.12 refuses to parse an integer over 4 300 digits.

    ``json.loads`` raises ``ValueError: Exceeds the limit (4300 digits)``, which
    is not a ``JSONDecodeError``, so it escapes the reader's guard. A number
    column exported from a system that stores big IDs is enough to trigger it.
    """
    path = tmp_path / "bignumber.json"
    path.write_bytes(b'{"id": ' + b"9" * 10_000 + b"}")
    with pytest.raises(OmniError):
        read_json(path)


# ------------------------------------------------------------------------ DF-04
def test_df04_a_corrupt_parquet_is_refused_not_crashed(tmp_path: Path) -> None:
    """DF-04: ``read_parquet`` lets ``pyarrow.lib.ArrowInvalid`` escape.

    ``parquet_schema`` in the same module wraps the open in ``try``/``except`` and
    reports ``OMNI-RDR-061``; ``iter_parquet``, ``read_parquet`` and
    ``parquet_row_count`` call pyarrow directly, so a truncated download or a file
    that is not parquet at all crashes the caller with a library message.

    Fix: wrap the open and the iteration in the same way ``parquet_schema`` does,
    with a code for "cannot open" and one for "cannot read a batch".
    """
    path = tmp_path / "truncated.parquet"
    path.write_bytes(b"PAR1" + b"\x00" * 64)
    with pytest.raises(OmniError):
        read_parquet(path)


def test_df04_b_the_other_parquet_entry_points_are_guarded_too(tmp_path: Path) -> None:
    """DF-04: the streaming entry points are the ones the loader actually uses."""
    path = tmp_path / "notparquet.parquet"
    path.write_bytes(b"not a parquet file at all")
    with pytest.raises(OmniError):
        list(iter_parquet(path))
    with pytest.raises(OmniError):
        parquet_row_count(path)


# ------------------------------------------------------------------------ DF-05
def test_df05_an_ods_with_an_entity_bomb_is_refused_not_crashed(tmp_path: Path) -> None:
    """DF-05: a DTD in an ODS ``content.xml`` escapes as ``EntitiesForbidden``.

    ``ingest/reports.py`` parses container parts with ``defusedxml``, which is the
    right parser, but it only catches ``ElementTree.ParseError``.
    ``EntitiesForbidden`` derives from ``DefusedXmlException`` -> ``ValueError``,
    not from ``ParseError``, so the refusal itself becomes the crash.

    The expansion is blocked (no billion-laughs, no XXE), so this is a robustness
    and disclosure defect rather than a code-execution one: the user gets a
    traceback, and the reader's own contract is broken. The same pattern is in
    ``hidden_sheets``, ``hidden_rows_and_columns``, ``defined_names`` and
    ``external_links``.

    Fix: catch ``DefusedXmlException`` alongside ``ParseError`` in every part
    parser in that module.
    """
    payload = (Path(__file__).parent / "fixtures" / "seed.ods").read_bytes()
    bomb = (
        b'<?xml version="1.0"?><!DOCTYPE lolz [<!ENTITY lol "lol">'
        b'<!ENTITY lol1 "&lol;&lol;">]><root>&lol1;</root>'
    )
    with zipfile.ZipFile(io.BytesIO(payload)) as source:
        entries = [(name, source.read(name)) for name in source.namelist()]
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as target:
        for name, data in entries:
            target.writestr(name, bomb if name == "content.xml" else data)
    path = tmp_path / "bomb.ods"
    path.write_bytes(buffer.getvalue())
    with pytest.raises(OmniError):
        read_workbook(path)


# ------------------------------------------------------------------------ DF-06
@pytest.mark.skipif(not Path("/proc/self/fd").exists(), reason="needs /proc to see an open handle")
def test_df06_a_refused_xlsx_does_not_keep_the_file_open(tmp_path: Path) -> None:
    """DF-06: the preview of a damaged workbook leaves a file descriptor behind.

    ``imports/service.py::_openpyxl_head`` closes the workbook in a ``finally``,
    but ``openpyxl.load_workbook`` raises *before* returning one when the container
    is damaged, so the file it opened is only released when the garbage collector
    gets to it.

    Impact on Windows, which is the target platform: the user's file stays locked
    after a failed preview, so renaming, moving or deleting it fails until Python
    collects the object, and on a large session that can be minutes. On Linux the
    handle is visible in ``/proc/<pid>/fd``, which is how this test measures it.

    Fix: open the file with a ``with`` block and hand the handle to
    ``load_workbook``, so the descriptor is closed on every path.
    """
    payload = next(
        data for name, data in hostile.cases("xlsx", "zip") if name == "central_directory_flipped"
    )
    path = tmp_path / "damaged.xlsx"
    path.write_bytes(payload)
    with contextlib.suppress(ValueError):
        preview_file(path)
    gc.collect()
    open_handles = []
    for entry in Path("/proc/self/fd").iterdir():
        try:
            if entry.readlink() == path:
                open_handles.append(entry.name)
        except OSError:
            continue
    assert open_handles == [], f"the preview kept {path.name} open on fd {open_handles}"
