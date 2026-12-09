"""The audit trail: who did what, when, on which bytes.

Each event carries the hash of the previous event, so an edit anywhere in the
middle breaks the chain and :meth:`AuditTrail.verify` reports the first broken
sequence number. The trail records references (value ids, dataset hashes), never
raw personal data.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from omni.core.ids import canonical_json, sha256_hex

GENESIS: str = "GENESIS"


@dataclass(frozen=True, slots=True)
class AuditEvent:
    """One auditable action."""

    sequence: int
    at: datetime
    actor: str
    action: str
    target: str
    details: dict[str, Any]
    previous_hash: str
    event_hash: str

    @staticmethod
    def create(
        *,
        sequence: int,
        actor: str,
        action: str,
        target: str,
        details: dict[str, Any] | None = None,
        previous_hash: str = GENESIS,
        at: datetime | None = None,
    ) -> AuditEvent:
        """Build an event and compute its hash."""
        moment = at or datetime.now(UTC)
        payload = {
            "sequence": sequence,
            "at": moment.isoformat(),
            "actor": actor,
            "action": action,
            "target": target,
            "details": details or {},
            "previous_hash": previous_hash,
        }
        return AuditEvent(
            sequence=sequence,
            at=moment,
            actor=actor,
            action=action,
            target=target,
            details=details or {},
            previous_hash=previous_hash,
            event_hash=sha256_hex(canonical_json(payload)),
        )

    def to_dict(self) -> dict[str, Any]:
        """Serialise the event."""
        return {
            "sequence": self.sequence,
            "at": self.at.isoformat(),
            "actor": self.actor,
            "action": self.action,
            "target": self.target,
            "details": self.details,
            "previous_hash": self.previous_hash,
            "event_hash": self.event_hash,
        }


@dataclass(slots=True)
class AuditTrail:
    """An append-only list of audit events."""

    events: list[AuditEvent] = field(default_factory=list)

    def record(
        self,
        *,
        actor: str,
        action: str,
        target: str,
        details: dict[str, Any] | None = None,
        at: datetime | None = None,
    ) -> AuditEvent:
        """Append an event linked to the previous one."""
        previous = self.events[-1].event_hash if self.events else GENESIS
        event = AuditEvent.create(
            sequence=len(self.events) + 1,
            actor=actor,
            action=action,
            target=target,
            details=details,
            previous_hash=previous,
            at=at,
        )
        self.events.append(event)
        return event

    def verify(self) -> tuple[bool, int | None]:
        """Return ``(ok, first_broken_sequence)``."""
        previous = GENESIS
        for event in self.events:
            if event.previous_hash != previous:
                return False, event.sequence
            recomputed = AuditEvent.create(
                sequence=event.sequence,
                actor=event.actor,
                action=event.action,
                target=event.target,
                details=event.details,
                previous_hash=event.previous_hash,
                at=event.at,
            )
            if recomputed.event_hash != event.event_hash:
                return False, event.sequence
            previous = event.event_hash
        return True, None

    @property
    def head(self) -> str:
        """Hash of the last event (``GENESIS`` when empty)."""
        return self.events[-1].event_hash if self.events else GENESIS
