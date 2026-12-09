"""An audit log on disk whose lines hash into each other, keyed, and sealed.

The claim is that an edit anywhere is found and named: a changed line, a deleted
line, a reordered pair, a chain recomputed without the key, or the tail cut off
after a seal. Each of those is a separate test because each is a different way to
try it.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from omni.audit import AuditLog, LogEntry
from omni.core.ids import canonical_json


def _log(tmp_path: Path, *, key: bytes | None = None) -> AuditLog:
    log = AuditLog(tmp_path / "audit.jsonl", key=key)
    log.append(actor="منى", action="dataset.read", target="sales")
    log.append(actor="أحمد", action="report.build", target="sales", details={"rows": 5})
    log.append(actor="هدى", action="report.approve", target="sales")
    return log


def test_three_entries_chain_from_the_genesis_hash(tmp_path: Path) -> None:
    """Sequences count from one and each line points at the one before it."""
    log = _log(tmp_path)
    entries = log.entries()
    assert [entry.sequence for entry in entries] == [1, 2, 3]
    assert entries[0].previous_hash == "GENESIS"
    assert entries[1].previous_hash == entries[0].event_hash
    assert log.head() == entries[-1].event_hash
    assert log.verify() == (True, None)


def test_reopening_the_file_continues_the_chain(tmp_path: Path) -> None:
    """The chain lives in the file, not in memory."""
    _log(tmp_path)
    reopened = AuditLog(tmp_path / "audit.jsonl")
    assert len(reopened.entries()) == 3
    fourth = reopened.append(actor="سارة", action="audit.read", target="audit.jsonl")
    assert fourth.sequence == 4
    assert fourth.previous_hash == reopened.entries()[2].event_hash
    assert reopened.verify() == (True, None)


def test_editing_a_line_is_found_and_named(tmp_path: Path) -> None:
    """The hash of the line and of the one after it both stop matching."""
    log = _log(tmp_path)
    lines = log.path.read_text(encoding="utf-8").splitlines()
    tampered = json.loads(lines[1])
    tampered["action"] = "report.delete"
    lines[1] = json.dumps(tampered, ensure_ascii=False, sort_keys=True)
    log.path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    assert log.verify() == (False, 2)


def test_deleting_a_middle_line_is_found(tmp_path: Path) -> None:
    """A gap in the sequence numbers is a missing line, not a shorter log."""
    log = _log(tmp_path)
    lines = log.path.read_text(encoding="utf-8").splitlines()
    log.path.write_text(lines[0] + "\n" + lines[2] + "\n", encoding="utf-8")
    ok, broken = log.verify()
    assert not ok
    assert broken == 2


def test_reordering_two_lines_is_found(tmp_path: Path) -> None:
    """Swapping two entries breaks both their hashes."""
    log = _log(tmp_path)
    lines = log.path.read_text(encoding="utf-8").splitlines()
    log.path.write_text("\n".join([lines[0], lines[2], lines[1]]) + "\n", encoding="utf-8")
    assert log.verify()[0] is False


def test_a_keyed_log_cannot_be_rewritten_without_the_key(tmp_path: Path) -> None:
    """Recomputing the chain with plain SHA-256 does not match an HMAC chain."""
    key = b"test-key-0123456789"
    log = _log(tmp_path, key=key)
    entries = log.entries()
    forged: list[str] = []
    previous = "GENESIS"
    for index, entry in enumerate(entries):
        payload = {
            "sequence": index + 1,
            "at": entry.at,
            "actor": "forged",
            "action": entry.action,
            "target": entry.target,
            "details": entry.details,
            "previous_hash": previous,
        }
        digest = hashlib.sha256(canonical_json(payload)).hexdigest()
        forged.append(
            json.dumps(dict(payload, event_hash=digest), ensure_ascii=False, sort_keys=True)
        )
        previous = digest
    log.path.write_text("\n".join(forged) + "\n", encoding="utf-8")
    ok, broken = log.verify()
    assert not ok
    assert broken == 1


def test_the_seal_catches_a_cut_tail(tmp_path: Path) -> None:
    """A chain cannot notice that its own end was removed; the seal can."""
    log = _log(tmp_path)
    seal = log.seal()
    assert seal.is_file()
    assert log.verify_seal() == (True, "السجل مطابق لختمه")
    lines = log.path.read_text(encoding="utf-8").splitlines()
    log.path.write_text("\n".join(lines[:2]) + "\n", encoding="utf-8")
    ok, reason = log.verify_seal()
    assert not ok
    assert "عدد السطور اتغير" in reason


def test_appending_after_a_seal_needs_a_new_seal(tmp_path: Path) -> None:
    """The seal is a checkpoint, and the log says so instead of pretending."""
    log = _log(tmp_path)
    log.seal()
    log.append(actor="سارة", action="audit.read", target="audit.jsonl")
    ok, reason = log.verify_seal()
    assert not ok
    assert "3" in reason
    assert "4" in reason
    log.seal()
    assert log.verify_seal()[0] is True


def test_a_broken_log_refuses_to_be_sealed(tmp_path: Path) -> None:
    """Sealing a chain that does not add up would make the seal a lie."""
    log = _log(tmp_path)
    lines = log.path.read_text(encoding="utf-8").splitlines()
    log.path.write_text("\n".join(reversed(lines)) + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="مكسور"):
        log.seal()


def test_an_entry_needs_an_actor_an_action_and_a_target(tmp_path: Path) -> None:
    """An anonymous audit line is not evidence of anything."""
    log = AuditLog(tmp_path / "audit.jsonl")
    with pytest.raises(ValueError, match="actor"):
        log.append(actor=" ", action="dataset.read", target="sales")
    with pytest.raises(ValueError, match="action"):
        log.append(actor="منى", action="", target="sales")
    with pytest.raises(ValueError, match="target"):
        log.append(actor="منى", action="dataset.read", target="  ")


def test_a_line_missing_a_field_is_refused_when_the_log_is_read(tmp_path: Path) -> None:
    """A hand-written line is an error to report, not an entry to trust."""
    path = tmp_path / "audit.jsonl"
    path.write_text(json.dumps({"sequence": 1, "actor": "x"}) + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="سطر سجل مش سليم"):
        AuditLog(path)
    entry = LogEntry.from_dict(
        {
            "sequence": 1,
            "at": "2026-12-08T10:00:00+00:00",
            "actor": "منى",
            "action": "dataset.read",
            "target": "sales",
            "details": {},
            "previous_hash": "GENESIS",
            "event_hash": "a" * 64,
        }
    )
    assert entry.sequence == 1
