"""Hostile files for every reader the import screen can reach.

One place that answers "what could arrive?" for each format, so the tests next to
this file only have to state the contract.

Three kinds of input, in increasing order of effort for the reader:

* a valid seed, generated at test time from the library the reader itself uses
  (openpyxl, python-docx, python-pptx, PyMuPDF, pyarrow) or shipped as a tiny
  fixture where nothing in the dependency list can write the format (.xls, .ods);
* damage applied to those bytes: truncation, a flipped header, a removed
  entry, a zip bomb, a path-traversal name, an XML entity bomb;
* format-specific attacks: deeply nested JSON, a 10 000-digit integer, a mail
  with 3 000 parts, a self-referencing PDF page tree, a parquet footer that
  claims more bytes than the file holds.

Nothing here asserts what a reader should *accept*. It only supplies the bytes;
the tests assert that a refusal is a typed ``OmniError`` (or, on the import
screen's path, one Arabic sentence) and never a bare Python exception.
"""

from __future__ import annotations

import base64
import io
import json
import sqlite3
import struct
import tempfile
import zipfile
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import cache, lru_cache
from pathlib import Path

import docx
import fastavro
import openpyxl
import pyarrow as pa
import pyarrow.parquet as pq
import pymupdf
from pptx import Presentation

FIXTURES = Path(__file__).with_name("fixtures")

#: The largest payload the in-process matrix builds. Anything bigger belongs in
#: ``test_fuzz_isolation.py``, where it is built inside a child process.
HUGE_TEXT = 5_000_000


# --------------------------------------------------------------------------- seeds
def seed_xlsx(path: Path) -> None:
    book = openpyxl.Workbook()
    sheet = book.active
    sheet.append(["الاسم", "الكمية", "السعر"])
    for index in range(20):
        sheet.append([f"صنف {index}", index, index * 1.5])
    book.save(path)


def seed_docx(path: Path) -> None:
    document = docx.Document()
    document.add_heading("تقرير", level=1)
    document.add_paragraph("فقرة أولى")
    document.add_table(rows=2, cols=2)
    document.save(path)


def seed_pptx(path: Path) -> None:
    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[1])
    slide.shapes.title.text = "عنوان"
    deck.save(path)


def seed_pdf(path: Path) -> None:
    document = pymupdf.open()
    page = document.new_page()
    page.insert_text((72, 72), "Invoice 123 total 456.78")
    document.save(path)


def seed_encrypted_pdf(path: Path) -> None:
    document = pymupdf.open()
    page = document.new_page()
    page.insert_text((72, 72), "secret")
    document.save(path, encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="pw", owner_pw="pw")


def seed_parquet(path: Path) -> None:
    pq.write_table(pa.table({"name": ["a", "b"], "qty": [1, 2]}), path)


def seed_eml(path: Path) -> None:
    path.write_bytes(
        b"From: a@example.com\r\nTo: b@example.com\r\nSubject: =?utf-8?b?2KrYs9iq?=\r\n"
        b"MIME-Version: 1.0\r\nContent-Type: multipart/mixed; boundary=X\r\n\r\n"
        b"--X\r\nContent-Type: text/plain; charset=utf-8\r\n\r\nhello\r\n"
        b"--X\r\nContent-Type: application/pdf\r\n"
        b"Content-Disposition: attachment; filename=a.pdf\r\n"
        b"Content-Transfer-Encoding: base64\r\n\r\nJVBERi0xLjQK\r\n--X--\r\n"
    )


def seed_json(path: Path) -> None:
    path.write_text(json.dumps([{"name": "a", "qty": 1}, {"name": "b", "qty": 2}]), "utf-8")


def seed_xml(path: Path) -> None:
    path.write_text(
        '<?xml version="1.0" encoding="utf-8"?>\n<root><row><name>a</name><qty>1</qty></row>'
        "<row><name>b</name><qty>2</qty></row></root>",
        "utf-8",
    )


def seed_csv(path: Path) -> None:
    """A small Arabic delimited file: a header and three rows."""
    path.write_text("الاسم,الكمية,السعر\nصنف أ,10,25.5\nصنف ب,3,7\nصنف ج,120,0.75\n", "utf-8")


def seed_tsv(path: Path) -> None:
    """The same shape with tabs instead of commas."""
    path.write_text("name\tqty\tprice\nitem a\t10\t25.5\nitem b\t3\t7\n", "utf-8")


def seed_xlsm(path: Path) -> None:
    """A workbook that carries a macro part, which must be hashed and never run."""
    seed_xlsx(path)
    payload = path.read_bytes()
    with zipfile.ZipFile(io.BytesIO(payload)) as source:
        entries = [(name, source.read(name)) for name in source.namelist()]
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as target:
        for name, data in entries:
            target.writestr(name, data)
        target.writestr("xl/vbaProject.bin", b'Attribute VB_Name = "Exploit"\r\n')
    path.write_bytes(buffer.getvalue())


def seed_sqlite(path: Path) -> None:
    """A real SQLite database with one table and two rows."""
    connection = sqlite3.connect(path)
    try:
        connection.execute("CREATE TABLE sales (name TEXT, qty INTEGER, price REAL)")
        connection.executemany(
            "INSERT INTO sales VALUES (?, ?, ?)",
            [("صنف أ", 10, 25.5), ("صنف ب", 3, 7.0)],
        )
        connection.commit()
    finally:
        connection.close()


def seed_ubl(path: Path) -> None:
    """A UBL invoice: the reader must find the invoice and its payable total."""
    path.write_text(
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<Invoice xmlns="urn:oasis:names:specification:ubl:schema:xsd:Invoice-2">\n'
        "  <ID>INV-2026-001</ID><IssueDate>2026-12-09</IssueDate>\n"
        "  <AccountingSupplierParty><Party><PartyLegalEntity>\n"
        "    <RegistrationName>شركة أ</RegistrationName>\n"
        "  </PartyLegalEntity></Party></AccountingSupplierParty>\n"
        '  <LegalMonetaryTotal><PayableAmount currencyID="EGP">1135.00</PayableAmount>\n'
        "  </LegalMonetaryTotal>\n"
        '  <InvoiceLine><ID>1</ID><InvoicedQuantity unitCode="EA">10</InvoicedQuantity>\n'
        '    <LineExtensionAmount currencyID="EGP">1000.00</LineExtensionAmount></InvoiceLine>\n'
        "</Invoice>\n",
        "utf-8",
    )


def seed_saft(path: Path) -> None:
    """A SAF-T audit file: the reader must find the sales invoice."""
    path.write_text(
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<AuditFile xmlns="urn:OECD:StandardAuditFile-Taxation:1.04">\n'
        "  <Header><AuditFileVersion>1.04</AuditFileVersion><CompanyID>EG1</CompanyID></Header>\n"
        "  <SourceDocuments><SalesInvoices>\n"
        "    <NumberOfEntries>1</NumberOfEntries>\n"
        "    <Invoice><InvoiceNo>FT 2026/1</InvoiceNo><InvoiceDate>2026-12-09</InvoiceDate>\n"
        "      <DocumentTotals><TaxPayable>170.00</TaxPayable><NetTotal>1000.00</NetTotal>\n"
        "        <GrossTotal>1170.00</GrossTotal></DocumentTotals></Invoice>\n"
        "  </SalesInvoices></SourceDocuments>\n"
        "</AuditFile>\n",
        "utf-8",
    )


def seed_fixture(name: str) -> Callable[[Path], None]:
    """Copy a shipped fixture; nothing in the dependency list can write these."""

    def build(path: Path) -> None:
        path.write_bytes((FIXTURES / name).read_bytes())

    return build


_SECTOR = 512
_CUTOFF = 4096
_ENDOFCHAIN = 0xFFFFFFFE
_FATSECT = 0xFFFFFFFD
_FREESECT = 0xFFFFFFFF
_NOSTREAM = 0xFFFFFFFF


def seed_msg(path: Path) -> None:
    """A structurally valid Outlook message in a real compound file.

    Nothing on a Linux build writes ``.msg`` (it is an Outlook container), so the
    bytes are assembled here: one FAT sector, two directory sectors, and one
    property stream per field the reader looks up. Every stream is declared at the
    mini-stream cutoff so the file needs no mini FAT, and the text decoder strips
    the NUL padding. The reader parses it end to end: subject, body, sender,
    recipients, message class and submit time.
    """
    path.write_bytes(_compound_message())


def _dir_entry(
    name: str,
    kind: int,
    *,
    left: int = _NOSTREAM,
    right: int = _NOSTREAM,
    child: int = _NOSTREAM,
    start: int = _ENDOFCHAIN,
    size: int = 0,
) -> bytes:
    """One 128-byte directory entry of a compound file."""
    encoded = name.encode("utf-16-le") + b"\x00\x00"
    raw = bytearray(128)
    raw[0 : len(encoded)] = encoded
    struct.pack_into("<H", raw, 64, len(encoded))
    raw[66] = kind  # 5 = root storage, 2 = stream
    raw[67] = 1  # black node
    struct.pack_into("<III", raw, 68, left, right, child)
    struct.pack_into("<I", raw, 116, start)
    struct.pack_into("<Q", raw, 120, size)
    return bytes(raw)


def _compound_message() -> bytes:
    """The bytes of a small but valid ``.msg``: 7 property streams, 30 KB."""
    epoch = datetime(1601, 1, 1, tzinfo=UTC)
    sent = datetime(2026, 12, 9, 9, 0, tzinfo=UTC)
    filetime = int((sent - epoch).total_seconds() * 10_000_000)
    streams = [
        ("__substg1.0_0037001F", "تقرير الربع الرابع".encode("utf-16-le")),
        ("__substg1.0_1000001F", "مرفق فاتورة ديسمبر، برجاء المراجعة.".encode("utf-16-le")),
        ("__substg1.0_0C1A001F", "سارة علي".encode("utf-16-le")),
        ("__substg1.0_0C1F001F", "sara@example.com".encode("utf-16-le")),
        ("__substg1.0_0E04001F", "muhamed@example.com".encode("utf-16-le")),
        ("__substg1.0_001A001F", "IPM.Note".encode("utf-16-le")),
        ("__substg1.0_00390040", filetime.to_bytes(8, "little")),
    ]
    fat = [_FATSECT, 2, _ENDOFCHAIN]  # sector 0 = FAT, sectors 1-2 = directory
    start = 3
    chains: list[int] = []
    for _name, _payload in streams:
        chains.append(start)
        for index in range(_CUTOFF // _SECTOR):
            last = index == _CUTOFF // _SECTOR - 1
            fat.append(_ENDOFCHAIN if last else start + index + 1)
        start += _CUTOFF // _SECTOR
    fat.extend([_FREESECT] * (128 - len(fat)))

    entries = [_dir_entry("Root Entry", 5, child=1)]
    for index, (name, _payload) in enumerate(streams):
        entries.append(
            _dir_entry(
                name,
                2,
                right=index + 2 if index + 1 < len(streams) else _NOSTREAM,
                start=chains[index],
                size=_CUTOFF,
            )
        )
    while len(entries) < 8:
        entries.append(_dir_entry("", 0))

    header = bytearray(512)
    header[0:8] = bytes.fromhex("d0cf11e0a1b11ae1")
    struct.pack_into("<H", header, 24, 0x003E)  # minor version
    struct.pack_into("<H", header, 26, 0x0003)  # major version 3
    struct.pack_into("<H", header, 28, 0xFFFE)  # little endian
    struct.pack_into("<H", header, 30, 9)  # 512-byte sectors
    struct.pack_into("<H", header, 32, 6)  # 64-byte mini sectors
    struct.pack_into("<I", header, 44, 1)  # one FAT sector
    struct.pack_into("<I", header, 48, 1)  # first directory sector
    struct.pack_into("<I", header, 56, _CUTOFF)  # mini stream cutoff
    struct.pack_into("<I", header, 60, _ENDOFCHAIN)  # no mini FAT
    struct.pack_into("<I", header, 68, _ENDOFCHAIN)  # no DIFAT sector
    struct.pack_into("<I", header, 76, 0)  # DIFAT[0] = the FAT sector
    for offset in range(80, 512, 4):
        struct.pack_into("<I", header, offset, _FREESECT)

    body = b"".join(payload[:_CUTOFF].ljust(_CUTOFF, b"\x00") for _name, payload in streams)
    return bytes(header) + struct.pack("<128I", *fat) + b"".join(entries[:8]) + body


# ---------------------------------------------------------------------- mutations
def _rebuild(
    payload: bytes, edit: Callable[[list[tuple[str, bytes]]], list[tuple[str, bytes]]]
) -> bytes:
    with zipfile.ZipFile(io.BytesIO(payload)) as source:
        entries = [(name, source.read(name)) for name in source.namelist()]
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as target:
        for name, data in edit(entries):
            target.writestr(name, data)
    return buffer.getvalue()


def _xml_bomb(entities: int = 10) -> bytes:
    return (
        b'<?xml version="1.0"?><!DOCTYPE lolz [<!ENTITY lol "lol">'
        + b"".join(
            f'<!ENTITY lol{i} "&lol{i - 1};&lol{i - 1};">'.encode() for i in range(1, entities + 1)
        )
        + b"]><root>&lol10;</root>"
    )


def zip_cases(payload: bytes) -> list[tuple[str, bytes]]:
    """Damage that survives, or does not, in a container format."""
    flipped = bytearray(payload)
    for offset in range(len(flipped) // 2, min(len(flipped), len(flipped) // 2 + 64)):
        flipped[offset] ^= 0xFF
    return [
        ("valid", payload),
        ("empty", b""),
        ("random_bytes", bytes(range(256)) * 8),
        ("truncated_half", payload[: len(payload) // 2]),
        ("truncated_after_first_entry", payload[: len(payload) // 8]),
        ("magic_removed", b"\x00\x00" + payload[2:]),
        ("zero_bytes_same_length", b"\x00" * len(payload)),
        ("central_directory_flipped", bytes(flipped)),
        (
            "xml_parts_replaced_with_noise",
            _rebuild(
                payload,
                lambda entries: [
                    (name, b"<broken" + b"x" * 100 if name.endswith((".xml", ".rels")) else data)
                    for name, data in entries
                ],
            ),
        ),
        ("first_entry_missing", _rebuild(payload, lambda entries: entries[1:])),
        (
            "path_traversal_entry",
            _rebuild(payload, lambda entries: [*entries, ("../../evil.xml", b"<x/>")]),
        ),
        (
            "entity_bomb_part",
            _rebuild(
                payload,
                lambda entries: [
                    (name, _xml_bomb() if name.endswith(".xml") else data) for name, data in entries
                ],
            ),
        ),
        (
            "external_entity_part",
            _rebuild(
                payload,
                lambda entries: [
                    (
                        name,
                        b'<?xml version="1.0"?><!DOCTYPE r ['
                        b'<!ENTITY x SYSTEM "file:///etc/passwd">]><root>&x;</root>'
                        if name.endswith(".xml")
                        else data,
                    )
                    for name, data in entries
                ],
            ),
        ),
    ]


def text_cases(payload: bytes) -> list[tuple[str, bytes]]:
    """Damage any byte stream can carry."""
    return [
        ("valid", payload),
        ("empty", b""),
        ("random_bytes", bytes(range(256)) * 8),
        ("truncated_half", payload[: len(payload) // 2]),
        ("utf16_claim", b"\xff\xfe" + payload.decode("utf-8").encode("utf-16-le")),
        ("latin1_bytes", payload.decode("utf-8").encode("latin-1", "replace")),
        ("nul_bytes", payload[: len(payload) // 2] + b"\x00" * 16 + payload[len(payload) // 2 :]),
    ]


def json_cases(payload: bytes) -> list[tuple[str, bytes]]:
    return [
        *text_cases(payload),
        ("deep_nesting_100k", b"[" * 100_000),
        ("deep_objects_50k", b'{"a":' * 50_000),
        ("huge_int_10k_digits", b'{"n":' + b"9" * 10_000 + b"}"),
        ("nan_and_infinity", b'{"a": NaN, "b": Infinity, "c": -Infinity}'),
        ("duplicate_keys", b'{"a": 1, "a": 2, "a": 3}'),
        ("top_level_string", b'"just a string"'),
        ("bom_only", b"\xef\xbb\xbf"),
        ("utf16_valid", json.dumps([{"a": 1}]).encode("utf-16")),
        ("utf32_valid", json.dumps([{"a": 1}]).encode("utf-32")),
        ("single_quote_keys", b"{'a': 1}"),
        ("trailing_comma", b'[{"a": 1},]'),
        ("huge_float_exponent", b'{"a": 1e999999}'),
        ("array_of_nulls_100k", b"[" + b",".join(b"null" for _ in range(100_000)) + b"]"),
    ]


def xml_cases(payload: bytes) -> list[tuple[str, bytes]]:
    return [
        *text_cases(payload),
        ("billion_laughs", _xml_bomb(11)),
        (
            "external_entity",
            b'<?xml version="1.0"?><!DOCTYPE r [<!ENTITY x SYSTEM "file:///etc/passwd">>'
            b"<root>&x;</root>",
        ),
        ("deep_nesting_100k", b"<a>" * 100_000 + b"</a>" * 100_000),
        (
            "many_attributes",
            b"<r " + b" ".join(b'a%d="1"' % index for index in range(20_000)) + b"/>",
        ),
        ("huge_text_node", b"<r>" + b"x" * HUGE_TEXT + b"</r>"),
        (
            "entity_bomb_in_attribute",
            b'<?xml version="1.0"?><!DOCTYPE r [<!ENTITY a "aaaaaaaaaa">]><r v="'
            + b"&a;" * 20_000
            + b'"/>',
        ),
    ]


def eml_cases(payload: bytes) -> list[tuple[str, bytes]]:
    parts = [b"MIME-Version: 1.0", b'Content-Type: multipart/mixed; boundary="X"', b""]
    for index in range(3_000):
        parts += [b"--X", b"Content-Type: text/plain", b"", f"part {index}".encode()]
    parts.append(b"--X--")
    nested = b"MIME-Version: 1.0\r\nContent-Type: multipart/mixed; boundary=X\r\n\r\n"
    for _ in range(60):
        nested += b"--X\r\nContent-Type: multipart/mixed; boundary=X\r\n\r\n"
    nested += b"--X--\r\n"
    return [
        *text_cases(payload),
        ("3000_parts", b"\r\n".join(parts)),
        ("60_deep_multipart", nested),
        ("broken_boundary", payload.replace(b"--X", b"--Y")),
        ("no_headers", b"just a body with no headers at all"),
        (
            "header_8bit",
            b"From: \xd9\x85\xd8\xad\xd9\x85\xd8\xaf <a@b.c>\r\nSubject: \xff\xfe\r\n\r\nbody",
        ),
    ]


def pdf_cases(payload: bytes) -> list[tuple[str, bytes]]:
    return [
        ("valid", payload),
        ("empty", b""),
        ("random_bytes", bytes(range(256)) * 8),
        ("truncated_half", payload[: len(payload) // 2]),
        ("header_removed", payload[8:]),
        ("zero_bytes_same_length", b"\x00" * len(payload)),
        ("no_pages", b"%PDF-1.4\n1 0 obj<</Type/Catalog>>endobj\ntrailer<</Root 1 0 R>>\n%%EOF\n"),
        ("deep_page_tree", b"%PDF-1.4\n" + b"1 0 obj<</Type/Pages/Kids[" * 5_000 + b"%%EOF\n"),
        (
            "huge_length_declared",
            b"%PDF-1.4\n1 0 obj<</Length 999999999999>>stream\n"
            + payload
            + b"\nendstream endobj\n",
        ),
        (
            "self_referencing",
            b"%PDF-1.4\n1 0 obj<</Length 2 0 R>>endobj\n2 0 obj 1 0 R endobj\n"
            b"trailer<</Root 1 0 R>>\n%%EOF\n",
        ),
        ("incremental_loop", payload + b"\ntrailer<</Prev 0 0 R/Size 1>>\n%%EOF\n"),
    ]


def parquet_cases(payload: bytes) -> list[tuple[str, bytes]]:
    return [
        ("valid", payload),
        ("empty", b""),
        ("random_bytes", bytes(range(256)) * 8),
        ("truncated_half", payload[: len(payload) // 2]),
        ("footer_magic_broken", payload[:-4] + b"XXXX"),
        ("header_magic_broken", b"XXXX" + payload[4:]),
        ("zero_bytes_same_length", b"\x00" * len(payload)),
        ("footer_length_huge", payload[:-8] + (2**31 - 1).to_bytes(4, "little") + payload[-4:]),
        (
            "footer_length_negative",
            payload[:-8] + (0xFFFFFFF0).to_bytes(4, "little") + payload[-4:],
        ),
    ]


def binary_cases(payload: bytes) -> list[tuple[str, bytes]]:
    return [
        ("valid", payload),
        ("empty", b""),
        ("random_bytes", bytes(range(256)) * 8),
        ("truncated_half", payload[: len(payload) // 2]),
        ("header_removed", payload[8:]),
        ("zero_bytes_same_length", b"\x00" * len(payload)),
        ("utf16_claim", b"\xff\xfe" + payload),
    ]


FAMILIES: dict[str, Callable[[bytes], list[tuple[str, bytes]]]] = {
    "zip": zip_cases,
    "text": text_cases,
    "json": json_cases,
    "xml": xml_cases,
    "eml": eml_cases,
    "pdf": pdf_cases,
    "parquet": parquet_cases,
    "binary": binary_cases,
}


# ----------------------------------------------------------------------- targets
@dataclass(frozen=True, slots=True)
class Target:
    """One reader, one suffix, one family of payloads."""

    name: str
    suffix: str
    seed: str
    family: str

    @property
    def id(self) -> str:
        """The reader and suffix as one stable id, for test names and reports."""
        return f"{self.name}{self.suffix}"


#: There is no ``xlsm`` seed here on purpose: an ``.xlsm`` is the same container
#: as an ``.xlsx`` with a different content type on the workbook part and a macro
#: part beside it, so ``test_fuzz_workbook_reports.py`` feeds its xlsm cases from
#: the xlsx seed and keeps the suffix. A hand-built .xlsm seed would be a fixture
#: nobody has measured, and adding one is not a fix for anything.
def seed_avro(path: Path) -> None:
    """An Avro container with a typed schema and three records."""
    schema = {
        "type": "record",
        "name": "row",
        "fields": [
            {"name": "id", "type": "int"},
            {"name": "name", "type": "string"},
            {"name": "amount", "type": "double"},
        ],
    }
    records = [
        {"id": 1, "name": "القاهرة", "amount": 10.5},
        {"id": 2, "name": "الجيزة", "amount": 4.0},
        {"id": 3, "name": "أسوان", "amount": 6.25},
    ]
    with path.open("wb") as handle:
        fastavro.writer(handle, schema, records)


OFX_TEXT = """OFXHEADER:100
DATA:OFXSGML
VERSION:102
SECURITY:NONE
ENCODING:USASCII

<OFX>
<BANKMSGSRSV1>
<STMTTRNRS>
<STMTRS>
<CURDEF>EGP
<BANKACCTFROM>
<BANKID>001
<ACCTID>1234567890
<ACCTTYPE>CHECKING
</BANKACCTFROM>
<BANKTRANLIST>
<STMTTRN>
<TRNTYPE>DEBIT
<DTPOSTED>20260105120000
<TRNAMT>-125.50
<FITID>TRN-001
<NAME>Vendor
</STMTTRN>
</BANKTRANLIST>
</STMTRS>
</STMTTRNRS>
</BANKMSGSRSV1>
</OFX>
"""

STATEMENT_ROWS_TEXT = """OFXHEADER:100
DATA:OFXSGML
VERSION:102

<OFX>
<BANKMSGSRSV1>
<STMTTRNRS>
<STMTRS>
<CURDEF>EGP
<BANKACCTFROM>
<ACCTID>1234567890
</BANKACCTFROM>
<BANKTRANLIST>
<STMTTRN>
<TRNTYPE>DEBIT
<DTPOSTED>20261201120000
<TRNAMT>-1250.75
<FITID>TRN-001
<NAME>ايجار المكتب
</STMTTRN>
<STMTTRN>
<TRNTYPE>CREDIT
<DTPOSTED>20261205093000
<TRNAMT>5000.00
<FITID>TRN-002
<NAME>دفعة عميل
</STMTTRN>
</BANKTRANLIST>
</STMTRS>
</STMTTRNRS>
</BANKMSGSRSV1>
</OFX>
"""

STATEMENT_DIRTY_TEXT = """OFXHEADER:100
DATA:OFXSGML
VERSION:102
SECURITY:NONE
ENCODING:USASCII

<OFX><BANKMSGSRSV1><STMTTRNRS><STMTRS><CURDEF>EGP
<BANKACCTFROM><BANKID>001<TYPE>CHECKING
<BANKTRANLIST>
<STMTTRN><TRNTYPE>DEBIT<DTPOSTED>20260105<TRNAMT>1 234,56<FITID>1<NAME>Vendor
<STMTTRN><TRNTYPE>CREDIT<DTPOSTED>31/02/2026<TRNAMT>(1,234.56)<FITID>2<NAME>عميل
<STMTTRN><TRNTYPE>DEBIT<DTPOSTED>٢٠٢٦٠١٠٧<TRNAMT>nan<FITID>3<NAME>
<STMTTRN><TRNTYPE>DEBIT<DTPOSTED>20260108<TRNAMT>inf<FITID>4<NAME>—</NAME>
<STMTTRN><TRNTYPE>DEBIT<DTPOSTED>20260109<TRNAMT>12%<FITID>5<NAME>خصم
<STMTTRN><TRNTYPE><DTPOSTED><TRNAMT><FITID><NAME>
</BANKTRANLIST></STMTRS></STMTTRNRS></BANKMSGSRSV1></OFX>
"""

MT940_TEXT = """{1:F01BANKEGPHAXXX0000000000}{2:O9401200260105BANKEGPHAXXX0000000000002601051200N}
{4:
:20:STATEMENT1
:25:001/12345678
:28C:1/1
:60F:C260101EGP0,00
:61:2601050105D125,50NTRFVENDOR
:86:Vendor payment
:62F:D260105EGP125,50
-}
"""

CAMT_TEXT = """<?xml version="1.0" encoding="UTF-8"?>
<Document xmlns="urn:iso:std:iso:20022:tech:xsd:camt.053.001.08">
  <BkToCstmrStmt><Stmt><Id>S1</Id><Acct><Id><IBAN>EG380019000500000000263180002</IBAN></Id></Acct>
    <Ntry><Amt Ccy="EGP">125.50</Amt><CdtDbtInd>DBIT</CdtDbtInd>
      <BookgDt><Dt>2026-01-05</Dt></BookgDt><AcctSvcrRef>R1</AcctSvcrRef></Ntry>
  </Stmt></BkToCstmrStmt>
</Document>
"""

ERP_TEXT = """Date,Account,Debit,Credit,Description
05/01/2026,1000,125.50,,Vendor payment
06/01/2026,2000,,125.50,Offset
"""

MANIFEST_TEXT = """{
  "id": "sample.analyzer",
  "name": "Sample analyzer",
  "version": "1.0.0",
  "sdk_version": 1,
  "kind": "analyzer",
  "entry": "sample.module:analyze",
  "provides": {"analyzers": ["sample"]}
}
"""


def seed_ofx(path: Path) -> None:
    """An OFX statement, the SGML dialect banks still export."""
    path.write_text(OFX_TEXT, encoding="utf-8")


def seed_statement_rows(path: Path) -> None:
    """A statement the reader accepts, so the table path is driven to its rows.

    ``OFX_TEXT`` above used to be refused (``OMNI-RDR-055``: no statement
    transactions), so every target seeded from it measured the refusal path only.
    It is a document the reader parses now; this seed stays beside it with two
    transactions, so the row path has a case of its own with a known shape.
    """
    path.write_text(STATEMENT_ROWS_TEXT, encoding="utf-8")


def seed_statement_dirty(path: Path) -> None:
    """A statement whose amount cells are the shapes a real export carries.

    ``1 234,56`` و`(1,234.56)` و`nan` و`inf` و`12%` وتاريخ مستحيل ورقم عربي-هندي
    وصف فاضي: الشكل اللي شاشة الاستيراد بتستقبله فعلًا، مش اللي المواصفة بتقوله.
    """
    path.write_text(STATEMENT_DIRTY_TEXT, encoding="utf-8")


def seed_mt940(path: Path) -> None:
    """An MT940 statement, the SWIFT text dialect."""
    path.write_text(MT940_TEXT, encoding="utf-8")


def seed_camt(path: Path) -> None:
    """A CAMT.053 statement, the ISO 20022 XML dialect."""
    path.write_text(CAMT_TEXT, encoding="utf-8")


def seed_erp(path: Path) -> None:
    """A vendor export: a CSV with its own date and amount spelling."""
    path.write_text(ERP_TEXT, encoding="utf-8")


def seed_manifest(path: Path) -> None:
    """A plugin manifest, the smallest file the plugin loader will accept."""
    path.write_text(MANIFEST_TEXT, encoding="utf-8")


#: رسم DXF صغير مكتوب بالإيد (R12، ASCII): خطين ونص، بوحدات ملليمتر. مكتوب كنص
#: عشان البذرة ما تعتمدش على كاتب ezdxf نفسه.
DXF_TEXT = """0
SECTION
2
HEADER
9
$INSUNITS
70
4
0
ENDSEC
0
SECTION
2
ENTITIES
0
LINE
8
WALLS
10
0.0
20
0.0
30
0.0
11
10.0
21
0.0
31
0.0
0
LINE
8
WALLS
10
0.0
20
5.0
30
0.0
11
10.0
21
5.0
31
0.0
0
TEXT
8
NOTES
10
0.0
20
12.0
30
0.0
40
0.5
1
مشروع فيلا النور
0
ENDSEC
0
EOF
"""


def seed_dxf(path: Path) -> None:
    """A small hand-written DXF drawing: two lines and one text."""
    path.write_text(DXF_TEXT, encoding="utf-8")


#: ملف قياس صغير: عمود وقت وقناتين بوحدتين، مكتوب بالإيد.
MEASUREMENT_TEXT = """Time,Flow (m3/h),Pressure (bar)
2026-01-05 08:00:00,12.5,2.10
2026-01-05 08:00:30,12.7,2.12
2026-01-05 08:01:00,12.6,2.14
"""


def seed_measurement(path: Path) -> None:
    """A small measurement export: one time column and two channels."""
    path.write_text(MEASUREMENT_TEXT, encoding="utf-8")


def seed_png(path: Path) -> None:
    """A page image, the input of the OCR path."""
    from PIL import Image, ImageDraw  # noqa: PLC0415 - only this seed needs it

    image = Image.new("RGB", (120, 40), "white")
    draw = ImageDraw.Draw(image)
    draw.text((4, 12), "125.50", fill="black")
    image.save(path, format="PNG")


SEEDS: dict[str, Callable[[Path], None]] = {
    "xlsx": seed_xlsx,
    "ods": seed_fixture("seed.ods"),
    "xls": seed_fixture("seed.xls"),
    "docx": seed_docx,
    "pptx": seed_pptx,
    "pdf": seed_pdf,
    "pdf_encrypted": seed_encrypted_pdf,
    "parquet": seed_parquet,
    "eml": seed_eml,
    "json": seed_json,
    "xml": seed_xml,
    "msg": seed_msg,
    "csv": seed_csv,
    "tsv": seed_tsv,
    "xlsm": seed_xlsm,
    "sqlite": seed_sqlite,
    "ubl": seed_ubl,
    "saft": seed_saft,
    "avro": seed_avro,
    "ofx": seed_ofx,
    "statement_dirty": seed_statement_dirty,
    "statement_rows": seed_statement_rows,
    "mt940": seed_mt940,
    "camt": seed_camt,
    "erp": seed_erp,
    "manifest": seed_manifest,
    "png": seed_png,
    "dxf": seed_dxf,
    "measurement": seed_measurement,
}

TARGETS: tuple[Target, ...] = (
    Target("read_workbook", ".xlsx", "xlsx", "zip"),
    Target("read_workbook", ".ods", "ods", "zip"),
    Target("read_workbook", ".xls", "xls", "binary"),
    Target("read_workbook", ".xlsb", "xlsx", "zip"),
    Target("read_docx", ".docx", "docx", "zip"),
    Target("read_pptx", ".pptx", "pptx", "zip"),
    Target("open_document", ".pdf", "pdf", "pdf"),
    Target("open_document_encrypted", ".pdf", "pdf_encrypted", "pdf"),
    Target("parquet_schema", ".parquet", "parquet", "parquet"),
    Target("read_parquet", ".parquet", "parquet", "parquet"),
    Target("read_eml", ".eml", "eml", "eml"),
    Target("read_msg", ".msg", "msg", "binary"),
    Target("read_json", ".json", "json", "json"),
    Target("read_generic_xml", ".xml", "xml", "xml"),
    Target("read_xbrl", ".xml", "xml", "xml"),
    Target("read_workbook", ".xlsm", "xlsm", "zip"),
    Target("read_ubl", ".xml", "ubl", "xml"),
    Target("read_saft", ".xml", "saft", "xml"),
    Target("load_table", ".csv", "csv", "text"),
    Target("load_table", ".tsv", "tsv", "text"),
    Target("sqlite_tables", ".sqlite", "sqlite", "binary"),
    Target("read_avro", ".avro", "avro", "binary"),
    Target("read_dxf", ".dxf", "dxf", "text"),
    Target("read_measurement_csv", ".csv", "measurement", "text"),
    Target("read_ofx", ".ofx", "ofx", "text"),
    Target("read_mt940", ".mt940", "mt940", "text"),
    Target("read_camt", ".xml", "camt", "xml"),
    Target("read_statement", ".ofx", "ofx", "text"),
    Target("read_statement_table", ".ofx", "statement_dirty", "text"),
    Target("read_statement_table", ".ofx", "statement_rows", "text"),
    Target("read_statement_file", ".ofx", "ofx", "text"),
    Target("bank_read_statement", ".mt940", "mt940", "text"),
    Target("read_export", ".csv", "erp", "text"),
    Target("read_text_sheet", ".csv", "csv", "text"),
    Target("read_document", ".docx", "docx", "zip"),
    Target("read_structured", ".json", "json", "json"),
    Target("ocr_image", ".png", "png", "binary"),
    Target("load_csv", ".csv", "csv", "text"),
    Target("parse_manifest", ".json", "manifest", "json"),
    Target("detect_encoding", ".csv", "csv", "text"),
    Target("sniff", ".xlsx", "xlsx", "zip"),
    Target("detect_kind", ".xlsx", "xlsx", "zip"),
    Target("structured_detect_kind", ".json", "json", "json"),
    Target("sniff_delimiter", ".csv", "csv", "text"),
    Target("detect_statement_format", ".ofx", "ofx", "text"),
)


@lru_cache(maxsize=1)
def seed_bytes() -> dict[str, bytes]:
    """The valid bytes of every seed, built once per session."""
    built: dict[str, bytes] = {}
    with tempfile.TemporaryDirectory() as folder:
        for name, build in SEEDS.items():
            path = Path(folder) / f"seed.{name.split('_')[0]}"
            build(path)
            built[name] = path.read_bytes()
    return built


@cache
@cache
def cases(seed: str, family: str) -> list[tuple[str, bytes]]:
    """Every payload for one seed and one damage family."""
    return FAMILIES[family](seed_bytes()[seed])


def matrix() -> list[tuple[Target, str, bytes]]:
    """Every (reader, case, payload) the contract test runs over."""
    return [
        (target, case, payload)
        for target in TARGETS
        for case, payload in cases(target.seed, target.family)
    ]


def b64(data: bytes) -> bytes:
    """Base64 without newlines, for the mail fixtures."""
    return base64.b64encode(data)
