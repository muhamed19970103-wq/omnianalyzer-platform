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
import tempfile
import zipfile
from collections.abc import Callable
from dataclasses import dataclass
from functools import cache, lru_cache
from pathlib import Path

import docx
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


def seed_fixture(name: str) -> Callable[[Path], None]:
    """Copy a shipped fixture; nothing in the dependency list can write these."""

    def build(path: Path) -> None:
        path.write_bytes((FIXTURES / name).read_bytes())

    return build


def seed_msg(path: Path) -> None:
    """A compound-file header only.

    A real ``.msg`` is written by Outlook, which no machine in this project has:
    the fixture set carries the header so the container parser is reached instead
    of the magic-number check, and the report says so.
    """
    path.write_bytes(bytes.fromhex("d0cf11e0a1b11ae1") + b"\x00" * 1016)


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
