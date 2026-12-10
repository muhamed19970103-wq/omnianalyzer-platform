"""Files built to hurt a reader: bombs, lying sizes, and payloads that must not run.

Every file in this module is generated here, byte by byte, so a test can hand the
import pipeline something an accountant would never produce on purpose:

* a workbook that expands from a few kilobytes to hundreds of megabytes;
* a container whose own directory says "small" while the data says otherwise;
* a PDF carrying JavaScript and a launch action;
* a Word file whose relationship points at the network;
* mail with a nested message, a zip of mail, and an attachment name that climbs
  out of its folder;
* each of the above cut in half.

Nothing here is a customer file, and nothing here is committed as binary: the
tests write these into ``tmp_path`` and delete them with it.

The helpers are deliberately small and readable. A fixture that is clever is a
fixture nobody can check.
"""

from __future__ import annotations

import io
import os
import signal
import socket
import struct
import sys
import tempfile
import zipfile
from collections.abc import Iterator
from contextlib import contextmanager
from email.message import EmailMessage
from pathlib import Path

#: The bytes every one of these payloads would leave behind if it ran. A test
#: that finds this file on disk knows the pipeline executed a document.
SENTINEL_NAME = "OMNI-HOSTILE-PAYLOAD-RAN.txt"

#: A host that resolves nowhere and a port nothing listens on. Anything that
#: reaches for it is a reader that went to the network.
UNROUTABLE_URL = "http://127.0.0.1:9/omni-hostile-fixture"


def _content_types_xlsx() -> str:
    return """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="rels"
           ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="xml" ContentType="application/xml"/>
  <Override PartName="/xl/workbook.xml"
            ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>
  <Override PartName="/xl/worksheets/sheet1.xml"
            ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>
</Types>"""


_ROOT_RELS = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1"
                Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument"
                Target="xl/workbook.xml"/>
</Relationships>"""


_WORKBOOK = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"
          xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">
  <sheets><sheet name="Sheet1" sheetId="1" r:id="rId1"/></sheets>
</workbook>"""


_WORKBOOK_RELS = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1"
                Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet"
                Target="worksheets/sheet1.xml"/>
</Relationships>"""


def sheet_xml(rows: int, columns: int = 8, declared_rows: int | None = None) -> bytes:
    """A worksheet of plain numbers, streamed out row by row.

    ``declared_rows`` writes a ``<dimension>`` element that claims a different
    size than the sheet really has, which is the "declared small, actually huge"
    case in its purest form: the header is the only part a cheap reader looks at.
    """
    declared = declared_rows if declared_rows is not None else rows
    parts = [
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n',
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">',
        f'<dimension ref="A1:{chr(64 + min(columns, 26))}{declared}"/>',
        "<sheetData>",
    ]
    for row in range(1, rows + 1):
        cells = "".join(
            f'<c r="{chr(65 + column)}{row}"><v>{row}</v></c>' for column in range(columns)
        )
        parts.append(f'<row r="{row}">{cells}</row>')
    parts.append("</sheetData></worksheet>")
    return "".join(parts).encode()


def xlsx_bomb(path: Path, *, rows: int = 120_000, columns: int = 8) -> Path:
    """A workbook whose sheet expands to far more than the file on disk.

    Deflate turns a million identical rows into a few kilobytes. The ratio is the
    attack: a mail gateway and a person both judge a file by its size on disk.
    """
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        archive.writestr("[Content_Types].xml", _content_types_xlsx())
        archive.writestr("_rels/.rels", _ROOT_RELS)
        archive.writestr("xl/workbook.xml", _WORKBOOK)
        archive.writestr("xl/_rels/workbook.xml.rels", _WORKBOOK_RELS)
        archive.writestr("xl/worksheets/sheet1.xml", sheet_xml(rows, columns))
    return path


def xlsx_with_macro_and_external_link(
    path: Path, *, marker: bytes, target: str = UNROUTABLE_URL
) -> Path:
    """A macro-enabled workbook that also points at a file on the network.

    The macro payload is a marker, not code: nothing here can run, which is the
    point. If a reader ever *did* execute it, the marker is what the test looks
    for.
    """
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", _content_types_xlsx())
        archive.writestr("_rels/.rels", _ROOT_RELS)
        archive.writestr("xl/workbook.xml", _WORKBOOK)
        archive.writestr("xl/_rels/workbook.xml.rels", _WORKBOOK_RELS)
        archive.writestr("xl/worksheets/sheet1.xml", sheet_xml(3, 3))
        archive.writestr("xl/vbaProject.bin", marker)
        archive.writestr(
            "xl/externalLinks/externalLink1.xml",
            """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<externalLink xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
  <externalBook xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"
                r:id="rId1"/>
</externalLink>""",
        )
        archive.writestr(
            "xl/externalLinks/_rels/externalLink1.xml.rels",
            f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1"
                Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/externalLinkPath"
                Target="{target}" TargetMode="External"/>
</Relationships>""",
        )
    return path


_DOCX_CONTENT_TYPES = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="rels"
           ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="xml" ContentType="application/xml"/>
  <Override PartName="/word/document.xml"
            ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
</Types>"""


def _document_xml(paragraphs: int = 3, body_text: str = "Invoice 410.40") -> bytes:
    runs = "".join(
        f"<w:p><w:r><w:t>{body_text}</w:t></w:r></w:p>" for _ in range(paragraphs)
    )
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
        ' xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        f"<w:body>{runs}</w:body></w:document>"
    ).encode()


def docx_with_external_relationship(path: Path, *, target: str = UNROUTABLE_URL) -> Path:
    """A Word file whose only interesting relationship is external.

    Word fetches such a target when it opens the document. A reader that keeps
    the promise "no network" has to read the part and leave the link alone.
    """
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", _DOCX_CONTENT_TYPES)
        archive.writestr("_rels/.rels", _ROOT_RELS.replace("xl/workbook.xml", "word/document.xml"))
        archive.writestr(
            "word/document.xml",
            _document_xml(
                paragraphs=2,
            ).replace(
                b"<w:body>",
                b'<w:body><w:p><w:hyperlink r:id="rId9"><w:r><w:t>prices</w:t></w:r>'
                b"</w:hyperlink></w:p>",
            ),
        )
        archive.writestr(
            "word/_rels/document.xml.rels",
            f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId9"
                Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink"
                Target="{target}" TargetMode="External"/>
</Relationships>""",
        )
    return path


def docx_bomb(path: Path, *, megabytes: int = 40) -> Path:
    """A Word file whose main part inflates to ``megabytes`` of XML text.

    The part is written to the archive in chunks: a fixture that has to build the
    whole payload in memory before it can be a bomb would need the memory the
    bomb is meant to exhaust.
    """
    chunk = b"<w:p><w:r><w:t>total</w:t></w:r></w:p>" * 4096
    remaining = megabytes * 1024 * 1024
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        archive.writestr("[Content_Types].xml", _DOCX_CONTENT_TYPES)
        archive.writestr("_rels/.rels", _ROOT_RELS.replace("xl/workbook.xml", "word/document.xml"))
        with archive.open("word/document.xml", "w") as part:
            part.write(
                b'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                b'<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                b"<w:body>"
            )
            while remaining > 0:
                part.write(chunk)
                remaining -= len(chunk)
            part.write(b"</w:body></w:document>")
    return path


def _pdf(objects: list[bytes]) -> bytes:
    """Assemble a PDF from object bodies, with a real cross-reference table."""
    out = bytearray(b"%PDF-1.7\n%\xe2\xe3\xcf\xd3\n")
    offsets: list[int] = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n".encode("ascii") + body + b"\nendobj\n"
    start = len(out)
    out += f"xref\n0 {len(objects) + 1}\n".encode("ascii")
    out += b"0000000000 65535 f \n"
    for offset in offsets:
        out += f"{offset:010d} 00000 n \n".encode("ascii")
    out += (
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{start}\n%%EOF\n"
    ).encode("ascii")
    return bytes(out)


def pdf_with_javascript_and_launch(path: Path, *, sentinel: Path) -> Path:
    """A PDF that asks the reader to run script and to launch a program.

    Both payloads aim at the same marker file. Neither can fire unless something
    in the pipeline actually honours the action, which is what the test checks.
    """
    javascript = "app.alert('omni');" + f"app.launchURL('{UNROUTABLE_URL}');"
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R /OpenAction 4 0 R "
        b"/Names << /JavaScript << /Names [(start) 4 0 R] >> >> >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] "
        b"/Annots [6 0 R] /Contents 7 0 R >>",
        b"<< /Type /Action /S /JavaScript /JS (" + javascript.encode("latin-1") + b") >>",
        b"<< /Type /Action /S /Launch /F (" + str(sentinel).encode("latin-1")
        + b") /Win << /F (" + str(sentinel).encode("latin-1") + b") >> >>",
        b"<< /Type /Annot /Subtype /Link /Rect [0 0 100 100] /A 5 0 R >>",
        b"<< /Length 44 >>\nstream\nBT /F1 12 Tf 40 800 Td (Invoice 410.40) Tj ET\nendstream",
    ]
    path.write_bytes(_pdf(objects))
    return path


def pdf_with_lying_stream_length(path: Path, *, megabytes: int = 60) -> Path:
    """A PDF whose stream header declares a small /Length over a huge body."""
    body = b"BT /F1 12 Tf 40 800 Td (total) Tj ET\n" * (megabytes * 1024 * 24)
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R >>",
        b"<< /Length 44 >>\nstream\n" + body + b"\nendstream",
    ]
    path.write_bytes(_pdf(objects))
    return path


def eml_with_nested_mail_and_traversal(path: Path, *, marker: bytes) -> Path:
    """Mail carrying an attachment name that climbs out, and mail inside mail.

    The name ``../../../<sentinel>`` is what a careless extractor turns into a
    write outside its own folder. A reader that only reports attachments never
    touches the filesystem, and this fixture proves which one it is.
    """
    inner = _eml_bytes(subject="inner", body="credit note", attachments={})
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("../../evil.eml", inner)
        archive.writestr("nested/../../evil-2.eml", inner)
    path.write_bytes(
        _eml_bytes(
            subject="Invoice 20260042",
            body="please find attached",
            attachments={
                f"../../../{SENTINEL_NAME}": marker,
                "inner.eml": inner,
                "bundle.zip": buffer.getvalue(),
            },
        )
    )
    return path


def eml_with_deep_recursion(path: Path, *, depth: int = 9) -> Path:
    """A message that contains itself, nine times over."""
    payload = _eml_bytes(subject="leaf", body="leaf", attachments={})
    for level in range(depth):
        payload = _eml_bytes(
            subject=f"level {level}", body="next", attachments={f"level-{level}.eml": payload}
        )
    path.write_bytes(payload)
    return path


def eml_with_zip_bomb_attachment(path: Path, *, megabytes: int = 40) -> Path:
    """A zip attachment holding one mail that inflates to ``megabytes``.

    Nothing here is a valid message; the point is the bytes a reader allocates
    before it discovers that. The zip is built in memory because a mail
    attachment has to be, but the inflated member is streamed.
    """
    buffer = io.BytesIO()
    with (
        zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as archive,
        archive.open("bomb.eml", "w") as member,
    ):
        member.write(b"Subject: bomb\n\n")
        chunk = b"x" * (1024 * 1024)
        for _ in range(megabytes):
            member.write(chunk)
    path.write_bytes(
        _eml_bytes(
            subject="carrier",
            body="see attached",
            attachments={"bomb.zip": buffer.getvalue()},
        )
    )
    return path


def _eml_bytes(*, subject: str, body: str, attachments: dict[str, bytes]) -> bytes:
    """One RFC 822 message with attachments, written without a mail library."""
    message = EmailMessage()
    message["From"] = "sender@example.com"
    message["To"] = "accountant@example.com"
    message["Subject"] = subject
    message.set_content(body)
    for name, payload in attachments.items():
        message.add_attachment(
            payload, maintype="application", subtype="octet-stream", filename=name
        )
    return message.as_bytes()


def forge_zip_sizes(source: Path, target: Path, *, declared_uncompressed: int = 1024) -> Path:
    """Copy a zip and rewrite its directory so it declares a size the data contradicts.

    Both the local header and the central directory are patched, because a
    reader may trust either one. The compressed data is untouched, so the
    inflation is exactly as large as it was.
    """
    data = bytearray(Path(source).read_bytes())
    patched = 0
    position = 0
    while True:
        position = data.find(b"PK\x03\x04", position)
        if position < 0:
            break
        struct.pack_into("<I", data, position + 22, declared_uncompressed)
        patched += 1
        position += 4
    position = 0
    while True:
        position = data.find(b"PK\x01\x02", position)
        if position < 0:
            break
        struct.pack_into("<I", data, position + 24, declared_uncompressed)
        patched += 1
        position += 4
    if patched == 0:
        raise AssertionError(f"{source} holds no zip entries to patch")
    target.write_bytes(bytes(data))
    return target


def truncated(source: Path, target: Path, *, keep: float = 0.5) -> Path:
    """The first ``keep`` share of a file, cut in the middle of its data."""
    payload = source.read_bytes()
    target.write_bytes(payload[: max(1, int(len(payload) * keep))])
    return target


@contextmanager
def deadline(seconds: float) -> Iterator[None]:
    """Fail the block instead of hanging the suite when a parser will not stop.

    POSIX gets ``setitimer``: the signal is delivered inside the blocking call, so
    a parser stuck in C is stopped too. Windows has neither ``SIGALRM`` nor an
    interval timer, so a watchdog thread asks the interpreter to raise
    ``TimeoutError`` in this thread instead. That one interrupts Python bytecode
    only: a hang inside a C extension is caught there by the child-process budget
    in ``test_hostile_files_all_parsers``, not here. The difference is stated
    rather than papered over.
    """
    if hasattr(signal, "SIGALRM") and hasattr(signal, "setitimer"):
        _deadline_by_signal(seconds)
        yield
        return
    with _deadline_by_thread(seconds):
        yield


@contextmanager
def _deadline_by_signal(seconds: float) -> Iterator[None]:
    """POSIX: a real interval timer, which lands inside a C call too."""

    def _fire(_signum: int, _frame: object) -> None:
        raise TimeoutError(f"the parser was still running after {seconds}s")

    previous = signal.signal(signal.SIGALRM, _fire)
    signal.setitimer(signal.ITIMER_REAL, seconds)
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)


@contextmanager
def _deadline_by_thread(seconds: float) -> Iterator[None]:
    """Windows: a watchdog thread raises ``TimeoutError`` in this thread."""
    import ctypes  # noqa: PLC0415 - only the platform without setitimer needs it
    import threading  # noqa: PLC0415

    current = threading.get_ident()
    fired: list[bool] = []

    def _fire() -> None:
        fired.append(True)
        ctypes.pythonapi.PyThreadState_SetAsyncExc(
            ctypes.c_ulong(current), ctypes.py_object(TimeoutError)
        )

    watchdog = threading.Timer(seconds, _fire)
    watchdog.daemon = True
    watchdog.start()
    try:
        yield
    finally:
        watchdog.cancel()
        if fired:
            # Clear a request that has not been delivered yet, so it cannot
            # surface inside the next test as an unrelated TimeoutError.
            ctypes.pythonapi.PyThreadState_SetAsyncExc(ctypes.c_ulong(current), None)


def no_network(monkeypatch: object) -> list[str]:
    """Refuse every socket, and return the list that records any attempt."""
    attempts: list[str] = []

    def _refuse(*args: object, **_kwargs: object) -> None:
        attempts.append(repr(args[:2]))
        raise AssertionError(f"the reader went to the network: {args[:2]!r}")

    monkeypatch.setattr(socket, "socket", _refuse)  # type: ignore[attr-defined]
    monkeypatch.setattr(socket, "create_connection", _refuse)  # type: ignore[attr-defined]
    monkeypatch.setattr(socket, "getaddrinfo", _refuse)  # type: ignore[attr-defined]
    return attempts


def child_env() -> dict[str, str]:
    """The environment a limited child needs to import the same tree."""
    env = dict(os.environ)
    package = Path(__file__).resolve().parents[1] / "src"
    env["PYTHONPATH"] = os.pathsep.join([str(package), env.get("PYTHONPATH", "")]).strip(
        os.pathsep
    )
    env["HOME"] = env.get("HOME", tempfile.gettempdir())
    return env


#: Runs one parse in a child whose address space is capped, so "the reader read
#: the whole bomb" is a MemoryError in the child instead of an OOM on the box.
LIMITED_CHILD = r"""
import sys, traceback
limit = int(sys.argv[1]) * 1024 * 1024
try:
    import resource
except ImportError:
    resource = None

if resource is not None:
    resource.setrlimit(resource.RLIMIT_AS, (limit, limit))
    resource.setrlimit(resource.RLIMIT_FSIZE, (64 * 1024 * 1024, 64 * 1024 * 1024))
else:
    # Windows has no rlimit. A job object caps this process's committed memory,
    # so the allocation that would be a MemoryError on POSIX fails here too. If
    # the cap cannot be applied the child says so and still measures its peak:
    # the ceiling assertion is what judges the reader, the cap only protects the
    # machine it runs on.
    import ctypes
    from ctypes import wintypes

    class _Basic(ctypes.Structure):
        _fields_ = [
            ("PerProcessUserTimeLimit", ctypes.c_int64),
            ("PerJobUserTimeLimit", ctypes.c_int64),
            ("LimitFlags", wintypes.DWORD),
            ("MinimumWorkingSetSize", ctypes.c_size_t),
            ("MaximumWorkingSetSize", ctypes.c_size_t),
            ("ActiveProcessLimit", wintypes.DWORD),
            ("Affinity", ctypes.c_size_t),
            ("PriorityClass", wintypes.DWORD),
            ("SchedulingClass", wintypes.DWORD),
        ]

    class _Io(ctypes.Structure):
        _fields_ = [
            ("ReadOperationCount", ctypes.c_uint64),
            ("WriteOperationCount", ctypes.c_uint64),
            ("OtherOperationCount", ctypes.c_uint64),
            ("ReadTransferCount", ctypes.c_uint64),
            ("WriteTransferCount", ctypes.c_uint64),
            ("OtherTransferCount", ctypes.c_uint64),
        ]

    class _Extended(ctypes.Structure):
        _fields_ = [
            ("BasicLimitInformation", _Basic),
            ("IoInfo", _Io),
            ("ProcessMemoryLimit", ctypes.c_size_t),
            ("JobMemoryLimit", ctypes.c_size_t),
            ("PeakProcessMemoryUsed", ctypes.c_size_t),
            ("PeakJobMemoryUsed", ctypes.c_size_t),
        ]

    # JOB_OBJECT_LIMIT_PROCESS_MEMORY, and the class number of the struct above.
    JOB_OBJECT_LIMIT_PROCESS_MEMORY = 0x100
    JOBOBJECT_EXTENDED_LIMIT_INFORMATION = 9
    kernel32 = ctypes.windll.kernel32
    info = _Extended()
    info.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_PROCESS_MEMORY
    info.ProcessMemoryLimit = limit
    job = kernel32.CreateJobObjectW(None, None)
    applied = bool(job) and bool(
        kernel32.SetInformationJobObject(
            job, JOBOBJECT_EXTENDED_LIMIT_INFORMATION, ctypes.byref(info), ctypes.sizeof(info)
        )
    ) and bool(kernel32.AssignProcessToJobObject(job, kernel32.GetCurrentProcess()))
    if not applied:
        print("LIMIT-NOT-APPLIED the memory cap could not be set on this machine")
        sys.stdout.flush()

import faulthandler
faulthandler.enable()
code = sys.argv[2]


def peak_mb():
    # This process's own resident high-water mark, in MB. ru_maxrss cannot answer
    # this: the kernel carries it across fork and exec, so a child started from a
    # fat test session reports the session's pages as its own peak (measured here:
    # a child that never allocated more than 15 MB reports 717 MB when its parent
    # held 700 MB). VmHWM in /proc/self/status belongs to the address space exec
    # built, so it starts at the new program's own footprint.
    try:
        with open("/proc/self/status", encoding="ascii", errors="replace") as handle:
            for line in handle:
                if line.startswith("VmHWM:"):
                    return int(line.split()[1]) // 1024
    except OSError:
        pass
    from omni.storage.budget import peak_rss_bytes  # noqa: PLC0415 - the portable reader

    return peak_rss_bytes() // (1024 * 1024)


# What this process already costs before it reads anything: the interpreter and
# the libraries the parse imports, measured on its own address space (see
# peak_mb). The reader's cost is peak - baseline, so the ceiling judges the file
# and not the machine the suite happens to run on.
baseline = peak_mb()


try:
    exec(compile(code, "<hostile>", "exec"), {"__name__": "__hostile__"})
except MemoryError:
    print(f"MEMORY-EXHAUSTED peak={peak_mb()} baseline={baseline}")
    raise SystemExit(3)
except BaseException:
    traceback.print_exc()
    print(f"REFUSED peak={peak_mb()} baseline={baseline}")
    raise SystemExit(2)
print(f"ACCEPTED peak={peak_mb()} baseline={baseline}")
raise SystemExit(0)
"""


def python_executable() -> str:
    """The interpreter running the suite, for a child that imports the same code."""
    return sys.executable


__all__ = [
    "LIMITED_CHILD",
    "SENTINEL_NAME",
    "UNROUTABLE_URL",
    "child_env",
    "deadline",
    "docx_bomb",
    "docx_with_external_relationship",
    "eml_with_deep_recursion",
    "eml_with_nested_mail_and_traversal",
    "eml_with_zip_bomb_attachment",
    "forge_zip_sizes",
    "no_network",
    "pdf_with_javascript_and_launch",
    "pdf_with_lying_stream_length",
    "python_executable",
    "sheet_xml",
    "truncated",
    "xlsx_bomb",
    "xlsx_with_macro_and_external_link",
]
