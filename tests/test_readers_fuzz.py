"""Hostile files into every reader: a refusal with a code, never a crash or a hang.

The readers take bytes somebody else produced: a bank statement, a mail, an Outlook
container, a Word file, an XML submission, a Parquet extract, a spreadsheet a client
exported. A crash there loses the run; a hang loses the operator's afternoon. So every
case asserts one of exactly two outcomes - a value, or an ``OmniError`` subclass that
carries a code and a message - and every case is timed.

Deterministic: the garbage comes from a fixed seed, and the damaged files are built from
the project's own corpus builders and then broken on purpose.
"""

from __future__ import annotations

import contextlib
import io
import random
import time
import zipfile
from pathlib import Path
from typing import Any

import pytest
from tests.corpus_mail import build_deep_chain, build_mail
from tests.corpus_ooxml import build_docx
from tests.corpus_tabular import build as build_tabular

from omni.imports.service import (
    ImportRequest,
    detect_kind,
    execute,
    plan,
    preview,
    resolved_encoding,
    sniff_delimiter,
)
from omni.ingest.engine import ingest
from omni.readers.bank import detect_statement_format, read_statement_file
from omni.readers.mail import MAX_DEPTH, read_eml
from omni.readers.msg import read_msg
from omni.readers.ooxml import read_document
from omni.readers.structured import read_structured
from omni.readers.tabular import iter_parquet, parquet_schema, read_avro, read_parquet

#: One call may not take longer than this. A reader that stalls is worse than one that
#: refuses: there is no error to read and no file to fix.
SLOW_CALL_MS = 5000.0

#: How much a zip bomb is allowed to expand inside the reader under test.
BOMB_MB = 32


def _check(name: str, call: Any) -> str:
    """Run one case; accept a value or a refusal that carries a code, and time it.

    A refusal is judged by its code, not by its class: the project has more than one
    error base, and what an operator needs is a code to look up and a sentence to read.
    A bare ``ValueError``, a ``UnicodeDecodeError`` or an Arrow error has neither, so it
    counts as a crash here.
    """
    started = time.perf_counter()
    outcome = "value"
    failure: BaseException | None = None
    try:
        call()
    except Exception as error:
        outcome = "refused"
        failure = error
    elapsed = (time.perf_counter() - started) * 1000
    assert elapsed < SLOW_CALL_MS, f"{name}: took {elapsed:.0f} ms"
    if failure is not None:
        code = getattr(failure, "code", "")
        assert code, f"{name}: raised {type(failure).__name__} with no code: {failure}"
        assert str(failure).strip(), f"{name}: refused without a message"
    return outcome


def _zip(parts: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, payload in parts.items():
            archive.writestr(name, payload)
    return buffer.getvalue()


@pytest.fixture(scope="module")
def hostile(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Path]:  # noqa: PLR0915
    """Every damaged file the tests below feed to the readers."""
    root = tmp_path_factory.mktemp("hostile")
    files: dict[str, Path] = {}

    for suffix in (".csv", ".xlsx", ".docx", ".parquet", ".avro", ".eml", ".msg", ".xml", ".json"):
        path = root / f"empty{suffix}"
        path.write_bytes(b"")
        files[f"empty{suffix}"] = path

    generator = random.Random(1234)  # noqa: S311 - reproducible garbage is the point
    garbage = bytes(generator.randrange(256) for _ in range(4096))
    for suffix in (".csv", ".xlsx", ".docx", ".parquet", ".avro", ".eml", ".msg", ".xml", ".json"):
        path = root / f"garbage{suffix}"
        path.write_bytes(garbage)
        files[f"garbage{suffix}"] = path

    good_docx = root / "good.docx"
    build_docx(good_docx)
    whole = good_docx.read_bytes()
    files["truncated.docx"] = root / "truncated.docx"
    files["truncated.docx"].write_bytes(whole[: len(whole) // 2])
    files["cut.docx"] = root / "cut.docx"
    files["cut.docx"].write_bytes(whole[:20])

    files["missing_parts.docx"] = root / "missing_parts.docx"
    files["missing_parts.docx"].write_bytes(_zip({"[Content_Types].xml": b"<Types/>"}))

    files["bomb.docx"] = root / "bomb.docx"
    files["bomb.docx"].write_bytes(
        _zip(
            {
                "[Content_Types].xml": b"<Types/>",
                "word/document.xml": b"\x00" * (BOMB_MB * 1024 * 1024),
            }
        )
    )

    nested = "\n".join(
        f'<!ENTITY lol{level} "{(chr(120) if level == 0 else f"&lol{level - 1};") * 10}">'
        for level in range(9)
    )
    files["entities.xml"] = root / "entities.xml"
    files["entities.xml"].write_text(
        f'<?xml version="1.0"?>\n<!DOCTYPE root [\n{nested}\n]>\n<root>&lol8;</root>\n',
        encoding="utf-8",
    )
    files["external.xml"] = root / "external.xml"
    files["external.xml"].write_text(
        '<?xml version="1.0"?>\n<!DOCTYPE root [<!ENTITY x SYSTEM "file:///etc/passwd">]>\n'
        "<root>&x;</root>\n",
        encoding="utf-8",
    )
    files["truncated.xml"] = root / "truncated.xml"
    files["truncated.xml"].write_text("<root><a>1</a><b>", encoding="utf-8")

    tabular = build_tabular(root / "tabular", big_rows=100)
    parquet = tabular["parquet"].read_bytes()
    files["truncated.parquet"] = root / "truncated.parquet"
    files["truncated.parquet"].write_bytes(parquet[: len(parquet) // 2])
    avro = tabular["avro"].read_bytes()
    files["truncated.avro"] = root / "truncated.avro"
    files["truncated.avro"].write_bytes(avro[: len(avro) // 2])

    mail = build_mail(root / "mail")
    eml = mail["outer"].read_bytes()
    files["truncated.eml"] = root / "truncated.eml"
    files["truncated.eml"].write_bytes(eml[: len(eml) // 3])
    files["deep.eml"] = build_deep_chain(root / "deep", depth=MAX_DEPTH + 3)

    files["mixed.csv"] = root / "mixed.csv"
    files["mixed.csv"].write_text(
        "a;b,c\td\n1;2,3\t4\n5;6,7\t8\n" + 'x;"unbalanced\n' * 50,
        encoding="utf-8",
    )
    files["duplicate_headers.csv"] = root / "duplicate_headers.csv"
    files["duplicate_headers.csv"].write_text("name,name,name,,,\n1,2,3,4,5,6\n", encoding="utf-8")
    files["one_long_line.csv"] = root / "one_long_line.csv"
    files["one_long_line.csv"].write_text("a,b\n" + "1,2," * 200_000 + "\n", encoding="utf-8")
    files["damaged_encoding.csv"] = root / "damaged_encoding.csv"
    damaged = "اسم الشركة,المبلغ\nشركة النور,١٢٣٤٫٥٦\n".encode()
    files["damaged_encoding.csv"].write_bytes(damaged.decode("cp1252", "replace").encode("utf-8"))
    files["binary.csv"] = root / "binary.csv"
    files["binary.csv"].write_bytes(bytes(range(256)) * 20)
    files["statement.ofx"] = root / "statement.ofx"
    files["statement.ofx"].write_text("OFXHEADER:100\n\n<OFX><BANKMSGSRSV1>", encoding="utf-8")
    files["statement.mt940"] = root / "statement.mt940"
    files["statement.mt940"].write_text(":20:START\n:25:123\n:60F:C260101EGP100,", encoding="utf-8")
    return files


def test_the_bank_readers_refuse_or_read_every_hostile_file(hostile: dict[str, Path]) -> None:
    cases = [
        "empty.ofx",
        "garbage.ofx",
        "statement.ofx",
        "statement.mt940",
        "empty.csv",
        "binary.csv",
    ]
    for key in cases:
        path = hostile.get(key) or hostile["garbage.csv"].with_name(key)
        _check(f"detect_statement_format({key})", lambda path=path: detect_statement_format(path))
        _check(f"read_statement({key})", lambda path=path: read_statement_file(path))


def test_the_mail_reader_refuses_or_reads_every_hostile_file(hostile: dict[str, Path]) -> None:
    for key in ("empty.eml", "garbage.eml", "truncated.eml", "binary.csv", "deep.eml"):
        path = hostile[key]
        _check(f"read_eml({key})", lambda path=path: read_eml(path))


def test_a_deep_mail_chain_stops_at_the_declared_limit(hostile: dict[str, Path]) -> None:
    """The chain is deeper than the limit; it must stop, not recurse."""
    started = time.perf_counter()
    try:
        message = read_eml(hostile["deep.eml"])
    except Exception:
        message = None
    elapsed = (time.perf_counter() - started) * 1000
    assert elapsed < SLOW_CALL_MS
    depth = 0
    while message is not None and getattr(message, "nested", None):
        depth += 1
        message = message.nested
    assert depth <= MAX_DEPTH


def test_the_msg_reader_refuses_or_reads_every_hostile_file(hostile: dict[str, Path]) -> None:
    for key in ("empty.msg", "garbage.msg", "garbage.docx", "truncated.docx"):
        path = hostile[key]
        _check(f"read_msg({key})", lambda path=path: read_msg(path))


def test_the_ooxml_reader_refuses_or_reads_every_hostile_file(hostile: dict[str, Path]) -> None:
    for key in (
        "empty.docx",
        "garbage.docx",
        "truncated.docx",
        "cut.docx",
        "missing_parts.docx",
        "bomb.docx",
        "empty.xlsx",
        "garbage.xlsx",
    ):
        path = hostile[key]
        _check(f"read_document({key})", lambda path=path: read_document(path))


def test_a_zip_bomb_is_refused_or_bounded(hostile: dict[str, Path]) -> None:
    """A part that expands to tens of megabytes must not be read in unbounded."""
    started = time.perf_counter()
    with contextlib.suppress(Exception):
        read_document(hostile["bomb.docx"])
    elapsed = (time.perf_counter() - started) * 1000
    assert elapsed < SLOW_CALL_MS, f"the bomb took {elapsed:.0f} ms"


def test_the_structured_readers_refuse_or_read_every_hostile_file(hostile: dict[str, Path]) -> None:
    for key in (
        "empty.xml",
        "garbage.xml",
        "truncated.xml",
        "entities.xml",
        "external.xml",
        "empty.json",
        "garbage.json",
    ):
        path = hostile[key]
        _check(f"read_structured({key})", lambda path=path: read_structured(path))


def test_the_tabular_readers_refuse_or_read_every_hostile_file(hostile: dict[str, Path]) -> None:
    for key in ("empty.parquet", "garbage.parquet", "truncated.parquet"):
        path = hostile[key]
        _check(f"parquet_schema({key})", lambda path=path: parquet_schema(path))
        _check(f"read_parquet({key})", lambda path=path: read_parquet(path))
        _check(f"iter_parquet({key})", lambda path=path: list(iter_parquet(path)))
    for key in ("empty.avro", "garbage.avro", "truncated.avro"):
        path = hostile[key]
        _check(f"read_avro({key})", lambda path=path: read_avro(path))


def test_the_import_service_refuses_or_reads_every_hostile_file(hostile: dict[str, Path]) -> None:
    for key in (
        "empty.csv",
        "garbage.csv",
        "binary.csv",
        "mixed.csv",
        "duplicate_headers.csv",
        "one_long_line.csv",
        "damaged_encoding.csv",
        "empty.xlsx",
        "garbage.xlsx",
    ):
        path = hostile[key]
        request = ImportRequest(path=path, table_name="tb")
        _check(f"detect_kind({key})", lambda path=path: detect_kind(path))
        _check(f"resolved_encoding({key})", lambda request=request: resolved_encoding(request))
        _check(f"preview({key})", lambda request=request: preview(request, limit=10))
        _check(f"plan({key})", lambda request=request: plan(request))


def test_a_delimited_file_with_conflicting_separators_is_read_one_way_or_refused(
    hostile: dict[str, Path],
) -> None:
    for key in ("mixed.csv", "duplicate_headers.csv"):
        path = hostile[key]
        _check(f"sniff_delimiter({key})", lambda path=path: sniff_delimiter(path, "utf-8"))


def test_the_ingest_engine_refuses_or_ingests_every_hostile_file(hostile: dict[str, Path]) -> None:
    for key in (
        "empty.csv",
        "garbage.csv",
        "binary.csv",
        "one_long_line.csv",
        "empty.docx",
        "bomb.docx",
        "garbage.parquet",
        "truncated.parquet",
        "entities.xml",
        "deep.eml",
    ):
        path = hostile[key]
        _check(f"ingest({key})", lambda path=path: ingest(path))


def test_importing_into_a_connection_refuses_a_hostile_file_without_wrecking_it(
    hostile: dict[str, Path],
) -> None:
    import duckdb

    connection = duckdb.connect()
    try:
        for key in ("garbage.csv", "binary.csv", "empty.xlsx"):
            request = ImportRequest(path=hostile[key], table_name="tb")
            _check(f"execute({key})", lambda request=request: execute(request, connection))
        assert connection.execute("SELECT 42").fetchone()[0] == 42
    finally:
        connection.close()


def test_every_case_in_this_file_is_counted(hostile: dict[str, Path]) -> None:
    """The corpus is large enough to mean something and small enough to run fast."""
    assert len(hostile) >= 30
    assert _check(
        "read_structured(truncated.xml)", lambda: read_structured(hostile["truncated.xml"])
    ) in {"value", "refused"}
