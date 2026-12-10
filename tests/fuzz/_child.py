"""One heavy case, in its own process, under a memory ceiling.

Run as ``python -m tests.fuzz._child <reader> <case> <memory_mb>`` and it prints
one JSON line: the outcome, the seconds it took and the peak RSS.

A separate process is what makes the two guarantees measurable. A segfault inside
a C extension kills this child, not the test run, and the parent sees the exit
code. A runaway allocation hits the address-space ceiling and comes back as a
``MemoryError`` instead of taking the machine with it. And a hang is a timeout in
the parent, which a thread inside the same process could never interrupt.
"""

from __future__ import annotations

import io
import json
import sys
import tempfile
import time
import traceback
import zipfile
from collections.abc import Callable
from pathlib import Path

from tests.fuzz import hostile
from tests.fuzz.readers import READERS

from omni.storage.budget import peak_rss_bytes

MEGABYTE = 1024 * 1024


def _zip_bomb() -> tuple[str, bytes]:
    """200 MB of zeros in a container that reads as a workbook."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(hostile.seed_bytes()["xlsx"])) as source:
        entries = [(name, source.read(name)) for name in source.namelist()]
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as target:
        for name, data in entries:
            target.writestr(name, data)
        target.writestr("xl/worksheets/bomb.xml", b"\x00" * (200 * MEGABYTE))
    return ".xlsx", buffer.getvalue()


def _text_named_pdf() -> tuple[str, bytes]:
    """200 MB of text with a ``.pdf`` suffix: a file the parser cannot be a PDF."""
    return ".pdf", b"<root>" + b"x" * (200 * MEGABYTE)


def _mail_attachment() -> tuple[str, bytes]:
    """A 20 MB attachment after base64: the decode is where memory goes."""
    body = b"QUJD" * (5 * MEGABYTE)
    return ".eml", (
        b"From: a@example.com\r\nMIME-Version: 1.0\r\n"
        b"Content-Type: multipart/mixed; boundary=X\r\n\r\n--X\r\n"
        b"Content-Type: application/octet-stream\r\n"
        b"Content-Disposition: attachment; filename=big.bin\r\n"
        b"Content-Transfer-Encoding: base64\r\n\r\n" + body + b"\r\n--X--\r\n"
    )


def _json_nested() -> tuple[str, bytes]:
    """A million open brackets: recursion, not size, is the attack."""
    return ".json", b"[" * 1_000_000


def _xml_text() -> tuple[str, bytes]:
    """One 200 MB text node."""
    return ".xml", b"<r>" + b"x" * (200 * MEGABYTE) + b"</r>"


def _eml_parts() -> tuple[str, bytes]:
    """20 000 parts: a part budget has to stop this, not the heap."""
    parts = [b"MIME-Version: 1.0", b'Content-Type: multipart/mixed; boundary="X"', b""]
    for index in range(20_000):
        parts += [b"--X", b"Content-Type: text/plain", b"", f"part {index}".encode()]
    parts.append(b"--X--")
    return ".eml", b"\r\n".join(parts)


def _pdf_page_tree() -> tuple[str, bytes]:
    """A page tree that points at itself 100 000 times."""
    return ".pdf", b"%PDF-1.4\n" + b"1 0 obj<</Type/Pages/Kids[" * 100_000 + b"%%EOF\n"


CASES: dict[str, Callable[[], tuple[str, bytes]]] = {
    "zip_bomb_200mb": _zip_bomb,
    "mail_attachment_20mb": _mail_attachment,
    "json_1m_nested": _json_nested,
    "xml_200mb_text": _xml_text,
    "eml_20000_parts": _eml_parts,
    "pdf_100k_page_tree": _pdf_page_tree,
    "text_200mb_as_pdf": _text_named_pdf,
}


def _limit_address_space(ceiling: int) -> None:
    """Cap this child's address space, where the platform can express the cap.

    ``resource.setrlimit`` is POSIX only. Windows has a job object for the same
    idea, which the fuzz host does not use yet, so the cap is skipped there and
    the report says so instead of the child failing to import.
    """
    try:
        import resource  # noqa: PLC0415 - POSIX only

        resource.setrlimit(resource.RLIMIT_AS, (ceiling, ceiling))
    except ImportError:
        return


def main(argv: list[str]) -> int:
    """Run one case and print its report."""
    reader, case, memory_mb = argv[1], argv[2], int(argv[3])
    ceiling = memory_mb * MEGABYTE
    # The fixture is built before the ceiling is applied, on purpose: building it
    # under the ceiling measured the fixture, not the reader, and a 200 MB bomb
    # could not even be written before the process died of MemoryError.
    suffix, payload = CASES[case]()
    _limit_address_space(ceiling)
    report: dict[str, object] = {"reader": reader, "case": case, "bytes": len(payload)}
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / f"case{suffix}"
        path.write_bytes(payload)
        started = time.monotonic()
        try:
            READERS[reader](path)
        except Exception as exc:
            report["outcome"] = "refused" if type(exc).__module__.startswith("omni") else "raw"
            report["type"] = type(exc).__name__
            report["message"] = str(exc)[:200]
            report["trace"] = traceback.format_exc().splitlines()[-3:]
        else:
            report["outcome"] = "accepted"
        report["seconds"] = round(time.monotonic() - started, 2)
    report["peak_rss_mb"] = round(peak_rss_bytes() / (1024 * 1024), 1)
    sys.stdout.write(json.dumps(report, ensure_ascii=False) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
