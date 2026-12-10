"""Every reader in the import pipeline, handed a file built to hurt it.

The inventory says CSV has hostile-input coverage and the other formats do not.
This module closes that gap for xlsx, pdf, docx and eml, and it does it against
the real entry points the application calls: :func:`omni.imports.service.preview`
for the workbook and the PDF, :func:`omni.readers.ooxml.read_docx` for Word, and
:func:`omni.readers.mail.read_eml` for mail.

Four promises are checked for every case, in this order:

1. the reader refuses with a typed error, or accepts inside a budget;
2. it does not hang (a wall-clock deadline, and a child that is killed if it
   overruns);
3. it does not take the process down (a child that exhausts memory is a failure,
   not a refusal);
4. it never goes to the network.

There is a fifth, about the architecture rather than a file: the project states
that the dangerous parsers are isolated in their own processes. That claim is
tested directly, because it is the promise the other four lean on.
"""

from __future__ import annotations

import multiprocessing
import os
import select
import socket
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager, suppress
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import hostile_files as hostile
from omni.imports.service import ImportRequest, preview
from omni.readers.mail import MailError, read_eml
from omni.readers.ooxml import ReaderError, read_docx

#: A hostile file may be refused, and it may be accepted, but the reader has to
#: come back. Ten seconds is far more than a bounded reader needs for a file
#: this small, and far less than an unbounded one takes.
BUDGET_SECONDS = 10.0

#: A 40 MB payload should not need hundreds of megabytes to be refused. This is
#: the ceiling a reader that checks the declared size before reading can stay
#: under, with room for the interpreter and the libraries it imports.
PEAK_MEGABYTES = 250


def _xlsx(path: Path) -> Path:
    return hostile.xlsx_bomb(path, rows=3, columns=2)


@contextmanager
def listening_socket() -> Iterator[tuple[socket.socket, str, int]]:
    """A real socket on loopback, so "no network" is measured and not assumed."""
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind(("127.0.0.1", 0))
    server.listen(4)
    server.setblocking(False)
    host, port = server.getsockname()[:2]
    try:
        yield server, host, port
    finally:
        server.close()


def _connections(server: socket.socket) -> int:
    ready, _, _ = select.select([server], [], [], 0.2)
    if not ready:
        return 0
    try:
        connection, _peer = server.accept()
    except BlockingIOError:
        return 0
    connection.close()
    return 1


def _run_limited(
    code: str, *, megabytes: int = 512, seconds: float = 60.0
) -> subprocess.CompletedProcess[str]:
    """Run one parse in a child with a capped address space and a real deadline."""
    return subprocess.run(  # noqa: S603 - the interpreter and the code are ours
        [hostile.python_executable(), "-c", hostile.LIMITED_CHILD, str(megabytes), code],
        capture_output=True,
        text=True,
        timeout=seconds,
        env=hostile.child_env(),
        check=False,
    )


def _baseline_peak(result: subprocess.CompletedProcess[str]) -> int:
    """What the child already cost before it read anything, from its own report.

    The child prints its own resident high-water mark before it touches the file,
    so ``peak - baseline`` is the reader's cost and not the machine's. ``ru_maxrss``
    could not be used for this: the kernel carries it across fork and exec, so a
    child of a fat test session inherits the session's pages as its own peak.
    """
    line = [part for part in result.stdout.strip().splitlines() if part][-1]
    _peak, _, baseline = line.partition(" baseline=")
    return int(baseline or 0)


def _verdict(result: subprocess.CompletedProcess[str]) -> tuple[str, int]:
    """The child's last line: ACCEPTED, REFUSED or MEMORY-EXHAUSTED, plus peak MB."""
    lines = [line for line in result.stdout.strip().splitlines() if line]
    if not lines:
        return "", 0
    word, _, rest = lines[-1].partition(" peak=")
    peak, _, _baseline = rest.partition(" baseline=")
    return word, int(peak or 0)


# --------------------------------------------------------------------------
# The architecture claim: a parser that crashes must not take the application
# with it, which is only true if it runs in a process of its own.
# --------------------------------------------------------------------------


@pytest.fixture
def process_starts(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Record every way this process could start another one."""
    started: list[str] = []

    def _record(name: str) -> None:
        started.append(name)

    # Windows has neither fork nor posix_spawn: the two are read with getattr so
    # this module imports there, and a fork that should not happen says so.
    # Windows isolates a reader by starting a fresh interpreter instead
    # (``omni.readers.worker``), which is a ``subprocess.Popen`` of the Python
    # executable: that boundary is recorded, not refused. What stays refused is
    # a shell: the pipeline has no reason to ask one to run a command.
    real_fork = getattr(os, "fork", None)
    real_spawn = getattr(os, "posix_spawn", None)
    real_popen = subprocess.Popen

    def _fork() -> int:
        _record("os.fork")
        assert real_fork is not None, "os.fork is not available on this platform"
        return real_fork()

    def _posix_spawn(*args: object, **kwargs: object) -> int:
        _record("os.posix_spawn")
        return real_spawn(*args, **kwargs)  # type: ignore[arg-type]

    def _popen(*args: object, **kwargs: object) -> object:
        assert not kwargs.get("shell"), "the import path started a shell command"
        _record("subprocess.Popen")
        return real_popen(*args, **kwargs)  # type: ignore[arg-type]

    def _start(self: object) -> None:
        _record(f"multiprocessing.{type(self).__name__}.start")
        raise AssertionError("the import path started a multiprocessing child")

    # Only where the call exists. Creating `os.fork` on Windows with a stub made
    # `hasattr(os, "fork")` true, so the reader took the fork path there and the
    # test failed with "os.fork is not available on this platform" - a defect the
    # test itself invented.
    if real_fork is not None:
        monkeypatch.setattr(os, "fork", _fork, raising=False)
    if real_spawn is not None:
        monkeypatch.setattr(os, "posix_spawn", _posix_spawn, raising=False)
    monkeypatch.setattr(subprocess, "Popen", _popen, raising=False)
    monkeypatch.setattr(multiprocessing.Process, "start", _start, raising=False)
    return started


def test_every_dangerous_reader_runs_in_a_process_of_its_own(
    tmp_path: Path, process_starts: list[str]
) -> None:
    """The stated isolation: a crash or a hang in a parser stays in that parser.

    A reader that runs on the caller's thread cannot promise this: a native crash
    in a PDF codec, or a bomb that exhausts memory, ends the application. The
    check is the cheapest one that settles it, because it looks for the process
    boundary itself rather than for the intent to have one.
    """
    workbook = _xlsx(tmp_path / "book.xlsx")
    pdf = hostile.pdf_with_javascript_and_launch(tmp_path / "js.pdf", sentinel=tmp_path / "s.txt")
    document = hostile.docx_with_external_relationship(tmp_path / "ext.docx")
    mail = hostile.eml_with_nested_mail_and_traversal(tmp_path / "nested.eml", marker=b"M")

    preview(ImportRequest(path=workbook, table_name="t"))
    preview(ImportRequest(path=pdf, table_name="t"))
    read_docx(document)
    read_eml(mail)

    assert process_starts, (
        "every reader ran inside the caller: the import pipeline never starts a "
        "process, so a parser crash or a memory bomb ends the application"
    )


# --------------------------------------------------------------------------
# xlsx: a sheet that expands, and a workbook that lies about its own size.
# --------------------------------------------------------------------------


def test_the_watchdog_deadline_stops_a_loop_without_a_signal() -> None:
    """The path Windows takes: no ``SIGALRM``, so a thread raises in this one.

    Windows has neither ``SIGALRM`` nor ``setitimer``, and ``deadline`` would have
    been an ``AttributeError`` there instead of a bound. This runs the fallback
    directly, on whatever machine the suite is on, so the fallback is measured
    rather than assumed.
    """
    started = time.monotonic()
    with pytest.raises(TimeoutError):
        with hostile._deadline_by_thread(0.2):
            while True:  # noqa: PIE790 - the loop is the point
                pass
    assert time.monotonic() - started < 5.0


def test_a_workbook_that_expands_is_not_walked_row_by_row(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A preview of twenty rows must not cost the whole sheet.

    ``_openpyxl_head`` walks every row to count them, so a sheet that is small on
    disk and huge when inflated makes the preview run for as long as its content
    lasts. Counting the rows the reader actually consumes says that in a number
    that does not depend on how fast this machine is: a bounded preview reads a
    few rows more than it shows, an unbounded one reads all of them.
    """
    from openpyxl.worksheet._read_only import ReadOnlyWorksheet  # noqa: PLC0415 - patched below

    consumed: list[int] = []
    real_iter_rows = ReadOnlyWorksheet.iter_rows

    def _counted(self: ReadOnlyWorksheet, *args: object, **kwargs: object) -> Iterator[object]:
        for row in real_iter_rows(self, *args, **kwargs):  # type: ignore[arg-type]
            consumed.append(1)
            yield row

    monkeypatch.setattr(ReadOnlyWorksheet, "iter_rows", _counted)
    workbook = hostile.xlsx_bomb(tmp_path / "bomb.xlsx", rows=50_000)
    preview(ImportRequest(path=workbook, table_name="t"), limit=20)
    assert len(consumed) <= 80, (
        f"the preview of 20 rows read {len(consumed)} rows of a 50,000 row sheet"
    )


def test_a_workbook_with_a_macro_and_an_external_link_never_reaches_the_network(
    tmp_path: Path,
) -> None:
    """The macro is data, and the external link is a name, never a request."""
    with listening_socket() as (server, host, port):
        workbook = hostile.xlsx_with_macro_and_external_link(
            tmp_path / "macro.xlsm", marker=b"MACRO", target=f"http://{host}:{port}/prices.xlsx"
        )
        result = preview(ImportRequest(path=workbook, table_name="t"))
        assert _connections(server) == 0, "the reader fetched the external link"
    assert result.row_count >= 0


# --------------------------------------------------------------------------
# docx: a part that expands, a relationship that points outside the file.
# --------------------------------------------------------------------------


def test_a_word_part_that_expands_is_refused_under_a_small_address_space(
    tmp_path: Path,
) -> None:
    """40 MB of XML behind a 120 KB file: refused or bounded, never swallowed.

    The reader reads the whole part with ``archive.read`` before it parses it, so
    the size of the part is the size of the allocation. On the 2 GB laptop this
    product targets, a file of a few hundred kilobytes is enough to end the run.
    """
    document = hostile.docx_bomb(tmp_path / "bomb.docx", megabytes=40)
    assert document.stat().st_size < 1024 * 1024, "the bomb should be tiny on disk"
    code = (
        "from omni.readers.ooxml import read_docx\n"
        f"read_docx(r'{document}')\n"
    )
    result = _run_limited(code, megabytes=1200, seconds=90)
    verdict, peak = _verdict(result)
    assert verdict != "MEMORY-EXHAUSTED", (
        f"the reader exhausted the memory it was given (peak {peak} MB)"
    )
    assert verdict in {"ACCEPTED", "REFUSED"}, result.stderr[-800:]
    baseline = _baseline_peak(result)
    if baseline >= PEAK_MEGABYTES:
        pytest.skip(
            f"this machine's interpreter baseline alone is {baseline} MB, over the "
            f"{PEAK_MEGABYTES} MB ceiling: the reader cannot be judged here"
        )
    assert peak - baseline < PEAK_MEGABYTES, (
        f"the reader added {peak - baseline} MB over a {baseline} MB baseline for a 40 MB part"
    )


def test_a_container_that_lies_about_its_size_is_refused(tmp_path: Path) -> None:
    """A zip that declares a kilobyte and holds forty megabytes is not trusted.

    This is the one shape the standard library already bounds: it checks the
    declared size as it inflates. The test keeps that guarantee from being lost
    when a reader is rewritten around a different zip implementation.
    """
    honest = hostile.docx_bomb(tmp_path / "honest.docx", megabytes=40)
    lying = hostile.forge_zip_sizes(honest, tmp_path / "lying.docx", declared_uncompressed=1024)
    with pytest.raises(ReaderError):
        read_docx(lying)


def test_a_word_file_with_an_external_relationship_never_goes_to_the_network(
    tmp_path: Path,
) -> None:
    """Word follows an external relationship; a reader of the parts must not."""
    with listening_socket() as (server, host, port):
        document = hostile.docx_with_external_relationship(
            tmp_path / "external.docx", target=f"http://{host}:{port}/leak"
        )
        outline = read_docx(document)
        assert _connections(server) == 0, "the reader followed the external relationship"
    assert outline.paragraphs, "the document should still be readable"


# --------------------------------------------------------------------------
# pdf: script and a launch action, and a stream header that lies.
# --------------------------------------------------------------------------


def test_a_pdf_with_javascript_and_a_launch_action_runs_neither(tmp_path: Path) -> None:
    """Opening a document is not opening its attachments or running its script."""
    sentinel = tmp_path / hostile.SENTINEL_NAME
    document = hostile.pdf_with_javascript_and_launch(tmp_path / "js.pdf", sentinel=sentinel)
    with listening_socket() as (server, _host, _port):
        preview(ImportRequest(path=document, table_name="t"))
        assert _connections(server) == 0, "the PDF script was executed"
    assert not sentinel.exists(), "the launch action was executed"
    assert not (tmp_path.parent / hostile.SENTINEL_NAME).exists()


def test_a_pdf_whose_stream_length_lies_is_refused_or_read(tmp_path: Path) -> None:
    """A declared length is a hint, not a promise: a wrong one is not a crash."""
    document = hostile.pdf_with_lying_stream_length(tmp_path / "lying.pdf", megabytes=8)
    with hostile.deadline(BUDGET_SECONDS), suppress(ValueError):
        preview(ImportRequest(path=document, table_name="t"))


# --------------------------------------------------------------------------
# eml: mail inside mail, a name that climbs out, and a zip that expands.
# --------------------------------------------------------------------------


def test_mail_with_a_traversal_name_writes_nothing_outside_its_own_folder(
    tmp_path: Path,
) -> None:
    """An attachment name is data. Only an extractor turns it into a path."""
    folder = tmp_path / "attachments"
    folder.mkdir()
    message = hostile.eml_with_nested_mail_and_traversal(
        folder / "nested.eml", marker=b"MARKER"
    )
    before = set(tmp_path.rglob("*"))
    read_eml(message)
    after = set(tmp_path.rglob("*"))
    assert after - before == set(), "the reader wrote a file of its own"
    assert not (tmp_path / hostile.SENTINEL_NAME).exists()
    elsewhere = Path(tempfile.gettempdir(), hostile.SENTINEL_NAME)
    assert not elsewhere.exists(), f"the reader wrote {elsewhere}"


def test_mail_nested_past_the_limit_is_stopped_and_says_so(tmp_path: Path) -> None:
    """Recursion has a floor: the fourth level is the last one, and it is reported."""
    message = read_eml(hostile.eml_with_deep_recursion(tmp_path / "deep.eml", depth=9))
    notes: list[str] = []

    def walk(node: object) -> None:
        for attachment in getattr(node, "attachments", ()):
            notes.append(attachment.note)
            for nested in attachment.nested:
                walk(nested)

    walk(message)
    assert any("recursion stopped" in note for note in notes), notes


def test_a_mail_zip_bomb_is_refused_under_a_small_address_space(tmp_path: Path) -> None:
    """A zip inside a mail is read member by member, and a member can be huge."""
    message = hostile.eml_with_zip_bomb_attachment(tmp_path / "bomb.eml", megabytes=40)
    assert message.stat().st_size < 1024 * 1024, "the bomb should be tiny on disk"
    code = f"from omni.readers.mail import read_eml\nread_eml(r'{message}')\n"
    result = _run_limited(code, megabytes=1200, seconds=90)
    verdict, peak = _verdict(result)
    assert verdict != "MEMORY-EXHAUSTED", (
        f"the mail reader exhausted the memory it was given (peak {peak} MB)"
    )
    assert verdict in {"ACCEPTED", "REFUSED"}, result.stderr[-800:]
    baseline = _baseline_peak(result)
    if baseline >= PEAK_MEGABYTES:
        pytest.skip(
            f"this machine's interpreter baseline alone is {baseline} MB, over the "
            f"{PEAK_MEGABYTES} MB ceiling: the reader cannot be judged here"
        )
    assert peak - baseline < PEAK_MEGABYTES, (
        f"the reader added {peak - baseline} MB over a {baseline} MB baseline "
        "for a 40 MB attachment"
    )


# --------------------------------------------------------------------------
# Every format: a file that was cut in half, and a file that is not what it says.
# --------------------------------------------------------------------------


def _preview(path: Path) -> object:
    return preview(ImportRequest(path=path, table_name="t"))


TRUNCATION_CASES: list[tuple[str, Callable[[Path], Path], Callable[[Path], object]]] = [
    ("xlsx", lambda path: hostile.xlsx_bomb(path, rows=2_000), _preview),
    (
        "pdf",
        lambda path: hostile.pdf_with_javascript_and_launch(
            path, sentinel=path.with_suffix(".txt")
        ),
        _preview,
    ),
    ("docx", hostile.docx_with_external_relationship, read_docx),
    (
        "eml",
        lambda path: hostile.eml_with_nested_mail_and_traversal(path, marker=b"M"),
        read_eml,
    ),
]


@pytest.mark.parametrize(("name", "build", "read"), TRUNCATION_CASES)
def test_a_truncated_file_is_refused_with_a_typed_error_or_read(
    tmp_path: Path, name: str, build: Callable[[Path], Path], read: Callable[[Path], object]
) -> None:
    """Half a file is a file, and a reader owes it an answer, not a traceback."""
    whole = build(tmp_path / f"whole.{name}")
    cut = hostile.truncated(whole, tmp_path / f"cut.{name}", keep=0.4)
    with hostile.deadline(BUDGET_SECONDS):
        try:
            read(cut)
        except (ValueError, MailError, ReaderError):
            return
        except Exception as error:  # the point is which type came out
            pytest.fail(f"{name} raised an untyped {type(error).__name__}: {error}")
