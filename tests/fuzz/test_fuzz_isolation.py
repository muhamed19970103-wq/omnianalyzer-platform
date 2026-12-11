"""P15-15: no hang, no runaway memory, no crash that takes the process with it.

The in-process matrix in ``test_fuzz_parsers.py`` proves the error contract on
ordinary hostile input. It cannot prove the two guarantees a user actually feels
when a file is huge or malicious: that the window comes back, and that the machine
does not run out of memory. Both need a process that can be killed, so every case
here runs in one:

* a 200 MB zip bomb inside a workbook;
* a 20 MB base64 attachment inside a mail;
* a million open brackets (recursion, not size);
* a 200 MB XML text node;
* a mail with 20 000 parts;
* a PDF page tree that points at itself 100 000 times.

Each child runs under an address-space ceiling, so a runaway allocation comes
back as ``MemoryError`` and is reported instead of swapping the box to death, and
under a wall-clock timeout in the parent, so a hang fails the test instead of the
run. These cases are marked ``slow``.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]

#: Enough address space for pyarrow and PyMuPDF to import, not enough to hide a
#: 200 MB payload turning into gigabytes.
CEILING_MB = 1500

#: A case that needs longer than this has hung for the person waiting on it.
TIMEOUT_SECONDS = 90

#: The payload may be held once; anything above this means it was copied per row.
PEAK_RSS_MB = 900

CASES = (
    pytest.param("read_workbook", "zip_bomb_200mb", id="read_workbook:zip_bomb_200mb"),
    pytest.param("read_eml", "mail_attachment_20mb", id="read_eml:mail_attachment_20mb"),
    pytest.param(
        "read_json",
        "json_1m_nested",
        id="read_json:json_1m_nested",
    ),
    pytest.param("read_generic_xml", "xml_200mb_text", id="read_generic_xml:xml_200mb_text"),
    pytest.param("read_eml", "eml_20000_parts", id="read_eml:eml_20000_parts"),
    pytest.param("open_document", "pdf_100k_page_tree", id="open_document:pdf_100k_page_tree"),
    pytest.param("open_document", "text_200mb_as_pdf", id="open_document:text_200mb_as_pdf"),
)


@pytest.mark.slow
@pytest.mark.parametrize(("reader", "case"), CASES)
def test_a_heavy_hostile_file_is_bounded(reader: str, case: str) -> None:
    """The child answers, keeps its memory under the ceiling, and says how it ended."""
    environment = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "PYTHONPATH": os.pathsep.join([str(REPO / "src"), str(REPO)]),
    }
    # The child gets a scrubbed environment, so a switch the job sets has to be
    # carried across by name. polars reads this one at import time; a host whose
    # CPU flags carry a name its list does not know dies before any test code.
    for carried in ("POLARS_SKIP_CPU_CHECK",):
        if os.environ.get(carried):
            environment[carried] = os.environ[carried]
    # A library that resolves its data folder from the home directory while it
    # imports has to find one: ezdxf raises «Could not determine home directory»
    # on a Windows child with none, which killed the reader before it ran. The
    # child is still scrubbed of everything else; these four are the home.
    for carried in ("USERPROFILE", "APPDATA", "HOME", "SYSTEMROOT"):
        if os.environ.get(carried):
            environment[carried] = os.environ[carried]
    try:
        done = subprocess.run(  # noqa: S603 - a fixed argv, no shell
            [sys.executable, "-m", "tests.fuzz._child", reader, case, str(CEILING_MB)],
            capture_output=True,
            text=True,
            timeout=TIMEOUT_SECONDS,
            env=environment,
            cwd=REPO,
            check=False,
        )
    except subprocess.TimeoutExpired:
        pytest.fail(f"{reader}:{case} did not finish within {TIMEOUT_SECONDS}s: it hangs")
    if done.returncode != 0:
        # A child that died while importing its own dependencies never reached the
        # file: it says nothing about whether the reader refused or accepted it, and
        # calling that a refusal would hide a broken runner behind a product verdict.
        early = "Traceback (most recent call last)" in done.stderr and not done.stdout.strip()
        pytest.fail(
            f"{reader}:{case} died with {done.returncode}"
            + (" before it ran: an import failed in the child" if early else "")
            + f": {done.stderr[-400:]}"
        )
    report = json.loads(done.stdout.strip().splitlines()[-1])
    assert report["outcome"] in {"accepted", "refused"}, (
        f"{reader}:{case} let {report.get('type')} escape: {report.get('message')}"
    )
    assert report["peak_rss_mb"] < PEAK_RSS_MB, (
        f"{reader}:{case} peaked at {report['peak_rss_mb']} MB"
    )
    assert report["seconds"] < TIMEOUT_SECONDS
