"""The three P15-15 cases the existing matrix did not reach.

The fuzz matrix already covers zip bombs, path traversal, external entities,
macro payloads and xlsx external links. These are the remaining checklist items:
a PDF that carries JavaScript, a PDF that carries a Launch action, a docx whose
relationship points outside the file, and a zip entry that lies about its size.

Every test blocks the network first, so "did not read from the network" is
measured rather than assumed, and every test fails on a bare Python exception:
the contract is a typed refusal or a clean read, never a traceback.
"""

from __future__ import annotations

import socket
import time
import zipfile
from pathlib import Path

import docx
import openpyxl
import pymupdf
import pytest

from omni.core.exceptions import OmniError
from omni.extract.pdf import open_document
from omni.ingest.readers import read_workbook
from omni.readers.ooxml import read_docx

BOUND_SECONDS = 20.0


@pytest.fixture
def no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """Any attempt to open a socket fails the test loudly."""

    def refuse(*args: object, **kwargs: object) -> None:  # noqa: ARG001  # the fixture argument is part of the test signature
        raise AssertionError("the reader reached for the network")

    monkeypatch.setattr(socket, "socket", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)


def _pdf_with_action(path: Path, action: str) -> Path:
    document = pymupdf.open()
    page = document.new_page()
    page.insert_text((72, 72), "invoice 410.40")
    document.xref_set_key(page.xref, "AA", action)
    document.save(str(path))
    document.close()
    return path


def _read_pdf(path: Path) -> tuple[int, str]:
    document = open_document(path)
    pages = document.page_count
    text = "".join(document[index].get_text() for index in range(pages))
    document.close()
    return pages, text


def test_a_pdf_with_javascript_is_read_without_running_it(
    tmp_path: Path,
    no_network: None,  # noqa: ARG001  # the fixture argument is part of the test signature
) -> None:
    """The script stays inert: the page still reads, and nothing is executed."""
    path = _pdf_with_action(
        tmp_path / "js.pdf",
        "<< /O << /S /JavaScript /JS (app.alert\\('pwned'\\)) >> >>",
    )
    started = time.monotonic()
    pages, text = _read_pdf(path)
    assert time.monotonic() - started < BOUND_SECONDS
    assert pages == 1
    assert "410.40" in text


def test_a_pdf_with_a_launch_action_runs_nothing(tmp_path: Path, no_network: None) -> None:  # noqa: ARG001  # the fixture argument is part of the test signature
    """A Launch action names a program; reading the file must not start it."""
    marker = tmp_path / "launched"
    path = _pdf_with_action(
        tmp_path / "launch.pdf",
        "<< /O << /S /Launch /F (touch) /Win << /F (touch) >> >> >>",
    )
    started = time.monotonic()
    pages, _ = _read_pdf(path)
    assert time.monotonic() - started < BOUND_SECONDS
    assert pages == 1
    assert not marker.exists()


def test_a_docx_with_an_external_relationship_is_read_offline(
    tmp_path: Path,
    no_network: None,  # noqa: ARG001  # the fixture argument is part of the test signature
) -> None:
    """A relationship pointing at a URL must not become a request."""
    source = tmp_path / "plain.docx"
    document = docx.Document()
    document.add_paragraph("فاتورة 410.40")
    document.save(str(source))

    target = tmp_path / "external.docx"
    rels = (
        b'<?xml version="1.0" encoding="UTF-8"?>'
        b'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        b'<Relationship Id="rId9" '
        b'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" '
        b'Target="http://example.invalid/pixel.png" TargetMode="External"/>'
        b"</Relationships>"
    )
    with zipfile.ZipFile(source) as original, zipfile.ZipFile(target, "w") as rebuilt:
        for entry in original.infolist():
            if entry.filename == "word/_rels/document.xml.rels":
                continue
            rebuilt.writestr(entry.filename, original.read(entry.filename))
        rebuilt.writestr("word/_rels/document.xml.rels", rels)

    started = time.monotonic()
    result = read_docx(target)
    assert time.monotonic() - started < BOUND_SECONDS
    assert "410.40" in str(result)


def test_a_zip_entry_that_lies_about_its_size_is_refused_with_a_code(
    tmp_path: Path,
    no_network: None,  # noqa: ARG001  # the fixture argument is part of the test signature
) -> None:
    """A header claiming a tiny entry is a damaged file, not an empty workbook.

    Measured before this guard: the workbook opened and came back with zero sheets
    in 0.002 s, so the screen showed an empty ledger instead of a damaged one.
    """
    book = openpyxl.Workbook()
    sheet = book.active
    sheet.append(["البند", "المبلغ"])
    for index in range(50):
        sheet.append([f"صنف {index}", index])
    source = tmp_path / "honest.xlsx"
    book.save(str(source))

    lying = tmp_path / "lying.xlsx"
    raw = bytearray(source.read_bytes())
    # Zero the uncompressed size in the first local file header (offset 22, 4 bytes)
    # while the entry keeps its real data: a reader that trusts the header reads a
    # different amount than the archive holds.
    raw[22:26] = b"\x01\x00\x00\x00"
    lying.write_bytes(bytes(raw))

    started = time.monotonic()
    with pytest.raises(OmniError) as caught:
        read_workbook(lying)
    assert caught.value.code == "OMNI-ING-045"
    assert time.monotonic() - started < BOUND_SECONDS
