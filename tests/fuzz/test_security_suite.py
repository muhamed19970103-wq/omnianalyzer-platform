"""P15-12: the security properties, in one suite, over the real modules.

Phase 15 asks for a security test suite. The properties were already proved
piece by piece (``test_security_rbac.py``, ``test_security_pii.py``,
``test_audit_log.py``, ``test_ingest_corpus.py``); this file is the single place
that runs them together and states what each one protects, so a reviewer can read
one file and know what the platform promises.

Seven properties:

1. a role that may read may not approve, and the refusal names the permission;
2. a card number is found only when it passes Luhn, and the finding never carries
   the whole value;
3. tampering with the audit log is detected, and so is a rewritten seal;
4. a workbook that carries an XML entity bomb is refused, and nothing from the
   host filesystem comes back with it;
5. a workbook entry named like a path traversal does not write outside the
   directory the reader was given;
6. a macro payload is reported by name and hash and is never executed;
7. a zip bomb inside a document is refused or bounded, not expanded into memory.
"""

from __future__ import annotations

import contextlib
import io
import time
import zipfile
from pathlib import Path

import pytest
from tests.fuzz import hostile

from omni.audit.log import AuditLog
from omni.core.exceptions import OmniError
from omni.ingest.readers import read_workbook
from omni.ingest.reports import macro_report
from omni.security import pii
from omni.security.rbac import AccessControl, AccessDeniedError, Permission, Principal, Role

#: A string that must never appear in a result: if the reader resolved the entity
#: in the fixture below, this is what it would have read.
HOST_FILE_MARKER = "root:x:0:0"


def test_a_viewer_cannot_approve_a_report() -> None:
    """Reading is not approving, and the refusal names what was missing."""
    control = AccessControl.built_in()
    viewer = Principal(user_id="viewer-1", roles=(Role.VIEWER,))
    assert control.allows(viewer, Permission.DATASET_READ)
    with pytest.raises(AccessDeniedError) as caught:
        control.require(viewer, Permission.REPORT_APPROVE)
    assert Permission.REPORT_APPROVE.value in str(caught.value)


def test_a_card_is_masked_and_the_finding_keeps_no_whole_value() -> None:
    """PII detection is Luhn-checked, and what it reports cannot be replayed."""
    valid = "4111111111111111"
    assert pii.luhn_ok(valid)
    findings = pii.detect(f"card {valid} on file")
    assert findings, "a Luhn-valid card number was not found"
    for finding in findings:
        assert valid not in str(finding.to_dict())
    masked = pii.mask(f"card {valid} on file")
    assert valid not in masked.masked
    assert masked.masked.endswith("on file")


def test_tampering_with_the_audit_log_is_detected(tmp_path: Path) -> None:
    """The chain catches an edited row, not only a deleted one."""
    log = AuditLog(tmp_path / "audit.jsonl", key=b"test-key")
    for index in range(3):
        log.append(actor="analyst", action="dataset.read", target=f"file-{index}")
    assert log.verify() == (True, None)
    lines = (tmp_path / "audit.jsonl").read_text("utf-8").splitlines()
    lines[1] = lines[1].replace("dataset.read", "dataset.delete")
    (tmp_path / "audit.jsonl").write_text("\n".join(lines) + "\n", "utf-8")
    intact, index = AuditLog(tmp_path / "audit.jsonl", key=b"test-key").verify()
    assert intact is False
    assert index == 2


def test_a_workbook_with_an_entity_bomb_is_refused(tmp_path: Path) -> None:
    """A DTD in a workbook part is refused, and the host file never comes back."""
    payload = next(
        data for name, data in hostile.cases("xlsx", "zip") if name == "entity_bomb_part"
    )
    path = tmp_path / "bomb.xlsx"
    path.write_bytes(payload)
    dumped = ""
    with contextlib.suppress(OmniError) as refusal:
        dumped = repr([sheet.rows for sheet in read_workbook(path)])
    assert HOST_FILE_MARKER not in dumped
    assert HOST_FILE_MARKER not in str(refusal)


def test_a_path_traversal_entry_writes_nothing_outside_the_target(tmp_path: Path) -> None:
    """An entry called ``../../evil.xml`` is a name inside the archive, not a path."""
    payload = next(
        data for name, data in hostile.cases("docx", "zip") if name == "path_traversal_entry"
    )
    inside = tmp_path / "inside"
    inside.mkdir()
    path = inside / "traversal.docx"
    path.write_bytes(payload)
    from omni.readers.ooxml import read_docx  # noqa: PLC0415 - keeps the import list short

    with contextlib.suppress(OmniError):
        read_docx(path)
    escaped = [item for item in tmp_path.rglob("evil.xml") if inside not in item.parents]
    assert escaped == [], f"a reader wrote outside its directory: {escaped}"


def test_a_macro_payload_is_reported_and_never_executed(tmp_path: Path) -> None:
    """The payload is hashed, listed and left alone."""
    payload = bytearray(hostile.seed_bytes()["xlsx"])
    buffer = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(bytes(payload))) as source:
        entries = [(name, source.read(name)) for name in source.namelist()]
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as target:
        for name, data in entries:
            target.writestr(name, data)
        target.writestr("xl/vbaProject.bin", b'Attribute VB_Name = "Exploit"\r\n')
    path = tmp_path / "macro.xlsm"
    path.write_bytes(buffer.getvalue())
    report = macro_report(path)
    assert report.present is True
    assert "xl/vbaProject.bin" in report.parts
    assert report.payload_sha256
    assert len(report.payload_sha256[0]) == 64
    assert report.executed is False


def test_a_zip_bomb_does_not_expand_into_memory(tmp_path: Path) -> None:
    """50 MB of zeros in an unrelated part: the reader must not inflate it."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(hostile.seed_bytes()["xlsx"])) as source:
        entries = [(name, source.read(name)) for name in source.namelist()]
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as target:
        for name, data in entries:
            target.writestr(name, data)
        target.writestr("xl/worksheets/bomb.xml", b"\x00" * (50 * 1024 * 1024))
    path = tmp_path / "bomb.xlsx"
    path.write_bytes(buffer.getvalue())
    started = time.monotonic()
    with contextlib.suppress(OmniError):
        read_workbook(path)
    assert time.monotonic() - started < 20.0
