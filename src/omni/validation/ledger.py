"""An append-only record of every decision, chained so it cannot be rewritten.

The platform's promise is that no value changes without a trace. The trace on a
single value says which rules ran on it; this ledger says what the platform did
with the value afterwards, in order, with the reason and the source, and it
chains every entry to the one before it so that an entry cannot be edited,
reordered or removed without breaking the chain.

Nothing here decides anything. It records decisions that were made elsewhere, so
that a report, an audit or a user asking "why did this number change" gets the
same answer months later.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Final

from omni.normalization.pipeline import NormalizedField
from omni.validation.findings import Finding, ValidationReport

#: The head of the chain before the first entry.
GENESIS: Final[str] = "0" * 64

#: What a ledger entry is about.
KINDS: Final[tuple[str, ...]] = ("normalize", "reject", "accept", "review", "finding")


def _hash(prev_hash: str, payload: dict[str, Any]) -> str:
    body = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(f"{prev_hash}\x1f{body}".encode()).hexdigest()


@dataclass(frozen=True, slots=True)
class LedgerEntry:
    """One recorded decision."""

    seq: int
    ts: str
    actor: str
    kind: str
    subject: str
    before: str
    after: str
    reason_ar: str
    source: str
    rule_id: str | None = None
    code: str | None = None
    prev_hash: str = GENESIS
    hash: str = ""

    def payload(self) -> dict[str, Any]:
        """Everything the hash covers, in one dictionary."""
        return {
            "seq": self.seq,
            "ts": self.ts,
            "actor": self.actor,
            "kind": self.kind,
            "subject": self.subject,
            "before": self.before,
            "after": self.after,
            "reason_ar": self.reason_ar,
            "source": self.source,
            "rule_id": self.rule_id,
            "code": self.code,
        }

    def recompute(self) -> str:
        """The hash this entry should carry, given its content and its predecessor."""
        return _hash(self.prev_hash, self.payload())

    def to_dict(self) -> dict[str, Any]:
        """Serialise the whole entry, hash included."""
        return {**self.payload(), "prev_hash": self.prev_hash, "hash": self.hash}


class DecisionLedger:
    """The running record: append, verify, and hand back as JSON lines."""

    def __init__(self, *, actor: str = "omni", entries: list[LedgerEntry] | None = None) -> None:
        """Start empty, or continue an existing chain."""
        self._actor = actor
        self._entries: list[LedgerEntry] = list(entries or ())

    def __len__(self) -> int:
        """How many decisions are recorded."""
        return len(self._entries)

    @property
    def entries(self) -> tuple[LedgerEntry, ...]:
        """The decisions, oldest first."""
        return tuple(self._entries)

    def record(
        self,
        *,
        kind: str,
        subject: str,
        before: str,
        after: str,
        reason_ar: str,
        source: str,
        rule_id: str | None = None,
        code: str | None = None,
        ts: str | None = None,
    ) -> LedgerEntry:
        """Append one decision, chained to the previous entry."""
        if kind not in KINDS:
            raise ValueError(f"unknown ledger kind {kind!r}; declared kinds are {', '.join(KINDS)}")
        previous = self._entries[-1].hash if self._entries else GENESIS
        draft = LedgerEntry(
            seq=len(self._entries) + 1,
            ts=ts or datetime.now(UTC).isoformat(),
            actor=self._actor,
            kind=kind,
            subject=subject,
            before=before,
            after=after,
            reason_ar=reason_ar,
            source=source,
            rule_id=rule_id,
            code=code,
            prev_hash=previous,
        )
        entry = LedgerEntry(**{**draft.payload(), "prev_hash": previous, "hash": draft.recompute()})
        self._entries.append(entry)
        return entry

    def record_normalization(self, field: NormalizedField) -> LedgerEntry:
        """Record what the normalization layer did with one field."""
        applied = field.trace.applied
        kind = "reject" if field.code else "normalize"
        reason = field.reason_ar or field.note_ar or field.explanation_ar
        return self.record(
            kind=kind,
            subject=field.field,
            before="" if field.original is None else str(field.original),
            after="" if field.value is None else str(field.value),
            reason_ar=reason,
            source=f"normalization policy: {field.policy.kind}",
            rule_id=applied[-1] if applied else None,
            code=field.code or field.note_code,
        )

    def record_finding(self, item: Finding) -> LedgerEntry:
        """Record one validation finding as a decision the platform made."""
        return self.record(
            kind="finding",
            subject=item.subject,
            before="",
            after="",
            reason_ar=item.message_ar,
            source=item.source or "",
            rule_id=item.rule_id,
            code=item.code,
        )

    def record_report(self, validation: ValidationReport) -> int:
        """Record every finding of one report; returns how many were written."""
        for item in validation.findings:
            self.record_finding(item)
        return len(validation.findings)

    def verify(self) -> bool:
        """Recompute the chain; any edit, reorder or deletion fails this."""
        previous = GENESIS
        for entry in self._entries:
            if entry.prev_hash != previous:
                return False
            if entry.hash != entry.recompute():
                return False
            previous = entry.hash
        return True

    def for_subject(self, subject: str) -> tuple[LedgerEntry, ...]:
        """Every decision recorded about one subject, oldest first."""
        return tuple(entry for entry in self._entries if entry.subject == subject)

    def to_jsonl(self, path: Path | str) -> Path:
        """Write the ledger as JSON lines, one entry per line."""
        target = Path(path)
        target.write_text(
            "\n".join(
                json.dumps(entry.to_dict(), ensure_ascii=False, sort_keys=True)
                for entry in self._entries
            )
            + ("\n" if self._entries else ""),
            encoding="utf-8",
        )
        return target

    @classmethod
    def from_jsonl(cls, path: Path | str, *, actor: str = "omni") -> DecisionLedger:
        """Read a ledger back; the caller verifies it before trusting it."""
        entries: list[LedgerEntry] = []
        for line in Path(path).read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            raw = json.loads(line)
            entries.append(
                LedgerEntry(
                    seq=int(raw["seq"]),
                    ts=str(raw["ts"]),
                    actor=str(raw["actor"]),
                    kind=str(raw["kind"]),
                    subject=str(raw["subject"]),
                    before=str(raw["before"]),
                    after=str(raw["after"]),
                    reason_ar=str(raw["reason_ar"]),
                    source=str(raw["source"]),
                    rule_id=raw.get("rule_id"),
                    code=raw.get("code"),
                    prev_hash=str(raw["prev_hash"]),
                    hash=str(raw["hash"]),
                )
            )
        return cls(actor=actor, entries=entries)
