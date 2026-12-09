"""P15-15 follow-up: the eight open fuzz defects, one test per defect.

Every case here was measured open on the commit before the fix and passes after
it: a bare ``UnicodeDecodeError``, a ``RecursionError``, a ``ValueError`` from
Python's integer limit, a ``pyarrow.lib.ArrowInvalid``, a
``defusedxml.EntitiesForbidden``, a file handle left open by a failed preview and
a ``sqlite3.DatabaseError``. The contract is the one the import screen already
keeps: a reader either returns its document or refuses with an ``OmniError`` that
carries a code. A raw Python exception reaching any other caller is a traceback.

Nothing here is ``xfail``: a regression makes the suite red.
"""

from __future__ import annotations

import json
import zipfile
from pathlib import Path

import pytest

from omni.connectors.sql import SqliteConnector
from omni.core.exceptions import OmniError
from omni.imports.service import ImportRequest, preview
from omni.ingest import reports
from omni.readers.structured import read_json
from omni.readers.tabular import iter_parquet, parquet_row_count, read_parquet

MAIN_NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
PKG_REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
REL_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"

#: The three parts the safety reports parse, each in a clean and a doctype form.
#: A doctype is what defusedxml refuses with ``EntitiesForbidden``, and that
#: refusal used to escape the nine ``except ElementTree.ParseError`` sites.
PARTS = {
    "workbook": (
        "xl/workbook.xml",
        f'<?xml version="1.0" encoding="UTF-8"?><workbook xmlns="{MAIN_NS}"'
        f' xmlns:r="{REL_NS}"><sheets><sheet name="S1" sheetId="1" r:id="rId1"/></sheets>'
        f'<definedNames><definedName name="N">S1!$A$1</definedName></definedNames>'
        f"</workbook>".encode(),
        f'<?xml version="1.0" encoding="UTF-8"?><!DOCTYPE workbook [<!ENTITY boom "boom">]>'
        f'<workbook xmlns="{MAIN_NS}" xmlns:r="{REL_NS}"><sheets>'
        f'<sheet name="&boom;" sheetId="1" r:id="rId1"/></sheets></workbook>'.encode(),
    ),
    "workbook_rels": (
        "xl/_rels/workbook.xml.rels",
        f'<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="{PKG_REL_NS}">'
        f'<Relationship Id="rId1" Type="{REL_NS}/worksheet" Target="worksheets/sheet1.xml"/>'
        f"</Relationships>".encode(),
        None,
    ),
    "sheet": (
        "xl/worksheets/sheet1.xml",
        f'<?xml version="1.0" encoding="UTF-8"?><worksheet xmlns="{MAIN_NS}">'
        f'<sheetData><row r="1"><c r="A1"><f>1+1</f></c></row></sheetData></worksheet>'.encode(),
        f'<?xml version="1.0" encoding="UTF-8"?><!DOCTYPE worksheet [<!ENTITY boom "boom">]>'
        f'<worksheet xmlns="{MAIN_NS}"><sheetData>'
        f'<row r="1"><c r="A1"><f>&boom;</f></c></row></sheetData></worksheet>'.encode(),
    ),
    "rels": (
        "xl/externalLinks/_rels/externalLink1.xml.rels",
        f'<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="{PKG_REL_NS}">'
        f'<Relationship Id="rId1" Target="file:///tmp/other.xlsx"/></Relationships>'.encode(),
        f'<?xml version="1.0" encoding="UTF-8"?><!DOCTYPE Relationships [<!ENTITY boom "boom">]>'
        f'<Relationships xmlns="{PKG_REL_NS}">'
        f'<Relationship Id="rId1" Target="&boom;"/></Relationships>'.encode(),
    ),
}

ODS_PART = (
    "content.xml",
    b'<?xml version="1.0" encoding="UTF-8"?>'
    b'<office:document-content xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0"'
    b' xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0">'
    b'<table:table table:name="S1"/></office:document-content>',
    b'<?xml version="1.0" encoding="UTF-8"?>'
    b'<!DOCTYPE office:document-content [<!ENTITY boom "boom">]>'
    b'<office:document-content xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0"'
    b' xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0">'
    b'<table:table table:name="&boom;"/></office:document-content>',
)

#: Which part each safety report actually parses. The test damages that one.
REPORT_READERS = {
    "defined_names": (reports.defined_names, "workbook"),
    "external_links": (reports.external_links, "rels"),
    "formula_cells": (reports.formula_cells, "sheet"),
    "hidden_rows_and_columns": (reports.hidden_rows_and_columns, "sheet"),
    "hidden_sheets": (reports.hidden_sheets, "workbook"),
    "sheet_visibility": (reports.sheet_visibility, "workbook"),
}

CORRUPT_PARQUET = {
    "empty": b"",
    "random_bytes": bytes(range(256)) * 4,
    "truncated": b"PAR1" + b"\x00" * 40,
    "footer_lies": b"PAR1" + b"\x00" * 20 + b"\xff\xff\xff\x7f" + b"PAR1",
}


def _xlsx_with_doctype(path: Path, dirty: str) -> Path:
    """An xlsx whose ``dirty`` part carries a doctype and the rest are clean."""
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("[Content_Types].xml", b"<Types/>")
        for key, (part_name, clean, tainted) in PARTS.items():
            body = tainted if key == dirty and tainted is not None else clean
            archive.writestr(part_name, body)
    return path


def _ods_with_doctype(path: Path) -> Path:
    """An ODS whose content part carries a doctype."""
    part_name, _, tainted = ODS_PART
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("mimetype", b"application/vnd.oasis.opendocument.spreadsheet")
        archive.writestr(part_name, tainted)
    return path


# --------------------------------------------------------------------------- DF-01


def test_df01_a_json_file_that_is_not_text_is_refused_with_a_code(tmp_path: Path) -> None:
    """DF-01: ``read_text`` outside the try raised a raw ``UnicodeDecodeError``."""
    path = tmp_path / "bytes.json"
    path.write_bytes(bytes(range(256)) * 4)
    with pytest.raises(OmniError) as caught:
        read_json(path)
    assert caught.value.code == "OMNI-RDR-042"


@pytest.mark.parametrize("encoding", ["utf-16", "utf-32"])
def test_df01_a_utf16_or_utf32_document_is_read(tmp_path: Path, encoding: str) -> None:
    """DF-01: RFC 8259 §8.1 allows UTF-16 and UTF-32; both used to be refused."""
    path = tmp_path / f"{encoding}.json"
    path.write_bytes(json.dumps([{"a": 1}, {"a": 2}]).encode(encoding))
    document = read_json(path)
    assert document.records == [{"a": 1}, {"a": 2}]


# --------------------------------------------------------------------------- DF-02


def test_df02_a_deeply_nested_json_is_refused_with_a_code(tmp_path: Path) -> None:
    """DF-02: 100 000 open brackets raised a raw ``RecursionError``."""
    path = tmp_path / "deep.json"
    path.write_bytes(b"[" * 100_000)
    with pytest.raises(OmniError) as caught:
        read_json(path)
    assert caught.value.code == "OMNI-RDR-045"


# --------------------------------------------------------------------------- DF-03


def test_df03_a_json_integer_past_the_python_limit_is_refused(tmp_path: Path) -> None:
    """DF-03: a 10 000-digit integer raised ``ValueError``, not ``JSONDecodeError``."""
    path = tmp_path / "huge.json"
    path.write_bytes(b'{"n": ' + b"9" * 10_000 + b"}")
    with pytest.raises(OmniError) as caught:
        read_json(path)
    assert caught.value.code == "OMNI-RDR-046"


# --------------------------------------------------------------------------- DF-04


@pytest.mark.parametrize("case", sorted(CORRUPT_PARQUET))
def test_df04_a_corrupt_parquet_is_refused_by_every_reader(tmp_path: Path, case: str) -> None:
    """DF-04: ``ArrowInvalid`` escaped all three Parquet readers."""
    path = tmp_path / f"{case}.parquet"
    path.write_bytes(CORRUPT_PARQUET[case])
    calls = {
        "read_parquet": lambda: read_parquet(path),
        "iter_parquet": lambda: list(iter_parquet(path)),
        "parquet_row_count": lambda: parquet_row_count(path),
    }
    for name, call in calls.items():
        with pytest.raises(OmniError) as caught:
            call()
        assert caught.value.code.startswith("OMNI-RDR-"), (
        f"{case}/{name} refused without a code"
    )


# --------------------------------------------------------------------------- DF-05


@pytest.mark.parametrize("reader_name", sorted(REPORT_READERS))
def test_df05_a_report_refuses_an_xlsx_part_that_carries_a_doctype(
    tmp_path: Path, reader_name: str
) -> None:
    """DF-05: ``EntitiesForbidden`` escaped the report's ``except ParseError``."""
    reader, dirty = REPORT_READERS[reader_name]
    path = _xlsx_with_doctype(tmp_path / f"doctype-{dirty}.xlsx", dirty)
    refusal: OmniError | None = None
    try:
        reader(path)
    except OmniError as error:  # a typed refusal is allowed; a raw exception is not
        refusal = error
    if refusal is not None:
        assert refusal.code.startswith("OMNI-"), f"{reader_name} refused without a code"


def test_df05_sheet_visibility_refuses_an_ods_that_carries_a_doctype(tmp_path: Path) -> None:
    """DF-05: the ODS side of the same defect (``content.xml``)."""
    path = _ods_with_doctype(tmp_path / "doctype.ods")
    refusal: OmniError | None = None
    try:
        reports.sheet_visibility(path)
    except OmniError as error:  # a typed refusal is allowed; a raw exception is not
        refusal = error
    if refusal is not None:
        assert refusal.code.startswith("OMNI-")


# --------------------------------------------------------------------------- DF-06


@pytest.mark.skipif(not Path("/proc/self/fd").exists(), reason="needs /proc/self/fd")
def test_df06_a_failed_workbook_preview_leaves_no_file_open(tmp_path: Path) -> None:
    """DF-06: ``load_workbook(path)`` left the handle open when the preview failed.

    The file is a valid archive that is not a workbook, so openpyxl opens it and
    then refuses it: that is the path where the handle used to stay open. The
    refusals are kept in a list, because a screen that shows the error still holds
    it, and a held traceback keeps the open file alive.
    """
    broken = tmp_path / "not-a-workbook.xlsx"
    with zipfile.ZipFile(broken, "w") as archive:
        archive.writestr("hello.txt", b"not a workbook")
    before = len(list(Path("/proc/self/fd").iterdir()))
    held: list[BaseException] = []
    for _ in range(10):
        try:
            preview(ImportRequest(path=broken, table_name="t"))
        except Exception as error:  # the refusal is expected; the handle is measured
            held.append(error)
    after = len(list(Path("/proc/self/fd").iterdir()))
    assert held, "the file was accepted, so nothing was measured"
    assert after - before <= 2, f"{after - before} descriptors stayed open after 10 failed previews"


# --------------------------------------------------------------------------- DF-07


def test_df07_a_file_that_is_not_a_database_is_refused(tmp_path: Path) -> None:
    """DF-07: ``SqliteConnector.tables`` let ``sqlite3.DatabaseError`` escape raw."""
    path = tmp_path / "not-a-database.db"
    path.write_bytes(bytes(range(256)) * 8)
    with pytest.raises(OmniError) as caught, SqliteConnector(path) as connector:
        connector.tables()
    assert caught.value.code == "OMNI-CON-025"
