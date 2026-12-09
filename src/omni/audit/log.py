"""A tamper-evident audit log on disk: a keyed hash chain, sealed at the end.

Every line carries the hash of the line before it, so an edit in the middle breaks
the chain and :meth:`AuditLog.verify` names the first sequence number that does not
add up. With a key, each hash is an HMAC instead of a bare SHA-256, so rewriting the
whole file and recomputing the chain needs the key and not just write access. The
seal is a small file holding the count and the head hash, which catches the one
thing a chain cannot: deleting the last lines.

What this does not do is stop someone who holds the key and can write the file.
Nothing on a single machine can; the seal is what makes the attempt visible.
"""

from __future__ import annotations

import hashlib
import hmac
import json
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from omni.core.ids import canonical_json

__all__ = ["GENESIS", "AuditLog", "LogEntry"]

#: The hash the first entry points at.
GENESIS = "GENESIS"


@dataclass(frozen=True)
class LogEntry:
    """One line of the log."""

    sequence: int
    at: str
    actor: str
    action: str
    target: str
    details: dict[str, Any]
    previous_hash: str
    event_hash: str

    def to_dict(self) -> dict[str, Any]:
        """The entry as the JSON object stored on its line."""
        return {
            "sequence": self.sequence,
            "at": self.at,
            "actor": self.actor,
            "action": self.action,
            "target": self.target,
            "details": self.details,
            "previous_hash": self.previous_hash,
            "event_hash": self.event_hash,
        }

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> LogEntry:
        """Read one line back, refusing a line that is missing a field."""
        try:
            return cls(
                sequence=int(raw["sequence"]),
                at=str(raw["at"]),
                actor=str(raw["actor"]),
                action=str(raw["action"]),
                target=str(raw["target"]),
                details=dict(raw["details"]),
                previous_hash=str(raw["previous_hash"]),
                event_hash=str(raw["event_hash"]),
            )
        except (KeyError, TypeError, ValueError) as error:
            raise ValueError(f"سطر سجل مش سليم: {error}") from error


def _digest(payload: dict[str, Any], key: bytes | None) -> str:
    """The hash of an entry: an HMAC when there is a key, a plain digest otherwise."""
    body = canonical_json(payload)
    if key:
        return hmac.new(key, body, hashlib.sha256).hexdigest()
    return hashlib.sha256(body).hexdigest()


class AuditLog:
    """An append-only log file whose lines hash into each other."""

    def __init__(self, path: str | Path, *, key: bytes | None = None) -> None:
        """Bind the log to a file and, optionally, to the key its hashes use."""
        self.path = Path(path)
        self.key = key
        self._entries: list[LogEntry] = []
        if self.path.is_file():
            self._entries = list(self._read())

    # ---- reading ------------------------------------------------------
    def _read(self) -> tuple[LogEntry, ...]:
        entries: list[LogEntry] = []
        for number, line in enumerate(self.path.read_text(encoding="utf-8").splitlines(), start=1):
            if not line.strip():
                continue
            try:
                entries.append(LogEntry.from_dict(json.loads(line)))
            except (ValueError, json.JSONDecodeError) as error:
                raise ValueError(f"السطر {number}: {error}") from error
        return tuple(entries)

    def entries(self) -> tuple[LogEntry, ...]:
        """Every entry in the log, in order."""
        return tuple(self._entries)

    def head(self) -> str:
        """The hash of the last entry, or the genesis hash when the log is empty."""
        return self._entries[-1].event_hash if self._entries else GENESIS

    # ---- writing ------------------------------------------------------
    def append(
        self,
        *,
        actor: str,
        action: str,
        target: str,
        details: dict[str, Any] | None = None,
        at: datetime | None = None,
    ) -> LogEntry:
        """Add one entry and return it."""
        for name, value in (("actor", actor), ("action", action), ("target", target)):
            if not value.strip():
                raise ValueError(f"بند السجل «{name}» فاضي")
        moment_iso = (at or datetime.now(UTC)).isoformat()
        payload = {
            "sequence": len(self._entries) + 1,
            "at": moment_iso,
            "actor": actor,
            "action": action,
            "target": target,
            "details": dict(details or {}),
            "previous_hash": self.head(),
        }
        entry = LogEntry(
            sequence=len(self._entries) + 1,
            at=moment_iso,
            actor=actor,
            action=action,
            target=target,
            details=dict(details or {}),
            previous_hash=self.head(),
            event_hash=_digest(payload, self.key),
        )
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry.to_dict(), ensure_ascii=False, sort_keys=True) + "\n")
        self._entries.append(entry)
        return entry

    # ---- checking -----------------------------------------------------
    def verify(self) -> tuple[bool, int | None]:
        """Whether every line adds up; the first sequence number that does not, if any."""
        previous = GENESIS
        for expected, entry in enumerate(self._read(), start=1):
            payload = {
                "sequence": entry.sequence,
                "at": entry.at,
                "actor": entry.actor,
                "action": entry.action,
                "target": entry.target,
                "details": entry.details,
                "previous_hash": entry.previous_hash,
            }
            if entry.sequence != expected:
                return False, expected
            if entry.previous_hash != previous:
                return False, entry.sequence
            if not hmac.compare_digest(_digest(payload, self.key), entry.event_hash):
                return False, entry.sequence
            previous = entry.event_hash
        return True, None

    @property
    def seal_path(self) -> Path:
        """Where the seal file for this log lives."""
        return self.path.with_name(self.path.name + ".head")

    def seal(self) -> Path:
        """Write the count and the head hash, so losing the last lines is visible."""
        ok, broken = self.verify()
        if not ok:
            raise ValueError(f"السجل مكسور عند السطر {broken}؛ مش هيتختم")
        self.seal_path.write_text(
            json.dumps({"count": len(self._entries), "head": self.head()}, indent=2),
            encoding="utf-8",
        )
        return self.seal_path

    def verify_seal(self) -> tuple[bool, str]:
        """Whether the log still matches its seal, with the reason when it does not."""
        if not self.seal_path.is_file():
            return False, "مفيش ختم للسجل"
        sealed = json.loads(self.seal_path.read_text(encoding="utf-8"))
        entries = self._read()
        if int(sealed.get("count", -1)) != len(entries):
            return False, f"عدد السطور اتغير: متختم على {sealed.get('count')} وبقى {len(entries)}"
        if str(sealed.get("head", "")) != (entries[-1].event_hash if entries else GENESIS):
            return False, "هاش آخر سطر مش زي المتختم"
        return True, "السجل مطابق لختمه"
