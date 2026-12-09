"""An append-only ledger of pack versions, so an active rule is never edited.

Every released ``(pack_id, version)`` is recorded with the SHA-256 of its file.
Editing a released pack in place changes that hash and is refused; a change is
a new version.

A pack is a chain of releases, and the ledger names the chain: ``superseded_by``
points at the release that replaced this one, and exactly one release per pack is
current. Two kinds of release exist:

* a release that moves the tax window must close the one it replaces the day
  before it starts, so no two versions claim the same day;
* a release that only fixes the evidence behind an unchanged window (a stored
  copy of a cited document, a rate promoted from provisional once its official
  text arrives) replaces the old one outright and leaves the window alone.

Nothing here touches the network.
"""

from __future__ import annotations

import hashlib
import itertools
import json
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import Any

__all__ = ["LedgerEntry", "LedgerError", "append", "check", "entry_for", "read_ledger"]


class LedgerError(ValueError):
    """Raised when a pack change would rewrite history."""


@dataclass(frozen=True)
class LedgerEntry:
    """One released pack version."""

    pack_id: str
    version: str
    sha256: str
    effective_from: str
    effective_to: str | None
    superseded_by: str | None = None

    def to_dict(self) -> dict[str, Any]:
        """Canonical, JSON-safe form."""
        return {
            "pack_id": self.pack_id,
            "version": self.version,
            "sha256": self.sha256,
            "effective_from": self.effective_from,
            "effective_to": self.effective_to,
            "superseded_by": self.superseded_by,
        }


def entry_for(path: str | Path) -> LedgerEntry:
    """Build the entry for a pack file as it is on disk now."""
    data = Path(path).read_bytes().replace(b"\r\n", b"\n")  # a Windows checkout may add CR
    raw = json.loads(data.decode("utf-8"))
    return LedgerEntry(
        pack_id=str(raw["pack_id"]),
        version=str(raw["version"]),
        sha256=hashlib.sha256(data).hexdigest(),
        effective_from=str(raw["effective_from"]),
        effective_to=raw.get("effective_to"),
    )


def read_ledger(path: str | Path) -> list[LedgerEntry]:
    """Read the ledger file; a missing file is an empty ledger."""
    file_path = Path(path)
    if not file_path.exists():
        return []
    return [LedgerEntry(**item) for item in json.loads(file_path.read_text(encoding="utf-8"))]


def _span_conflict(old: LedgerEntry, new: LedgerEntry) -> str | None:
    if date.fromisoformat(new.effective_from) < date.fromisoformat(old.effective_from):
        return f"{new.version} starts before {old.version}"
    if old.effective_to is None:
        return f"{old.version} is still open-ended; it must end the day before {new.version} starts"
    if date.fromisoformat(old.effective_to) != date.fromisoformat(new.effective_from) - timedelta(
        days=1
    ):
        return f"{old.version} ends {old.effective_to}, not the day before {new.effective_from}"
    return None


def append(ledger: list[LedgerEntry], new: LedgerEntry) -> list[LedgerEntry]:
    """Add ``new`` to the ledger, refusing a rewrite of an existing version."""
    for old in ledger:
        if old.pack_id == new.pack_id and old.version == new.version:
            if old.sha256 != new.sha256:
                raise LedgerError(
                    f"{new.pack_id}@{new.version} is already released with a different hash; "
                    "publish a new version instead of editing it"
                )
            return list(ledger)
    return [*ledger, new]


def _chain_problems(versions: list[LedgerEntry]) -> list[str]:
    """Problems inside one pack's chain of releases (empty = clean)."""
    if not any(entry.superseded_by for entry in versions):
        # A ledger written before the chain was recorded: fall back to dates alone.
        ordered = sorted(versions, key=lambda e: e.effective_from)
        return [
            f"{old.pack_id}: {reason}"
            for old, new in itertools.pairwise(ordered)
            if (reason := _span_conflict(old, new))
        ]
    problems: list[str] = []
    pack_id = versions[0].pack_id
    current = [entry for entry in versions if not entry.superseded_by]
    if len(current) != 1:
        names = ", ".join(entry.version for entry in current) or "none"
        problems.append(f"{pack_id}: {len(current)} releases are current ({names}); one must be")
    for old in versions:
        if not old.superseded_by:
            continue
        successor = next((e for e in versions if e.version == old.superseded_by), None)
        if successor is None:
            problems.append(
                f"{pack_id}: {old.version} is superseded by {old.superseded_by}, "
                "which is not in the ledger"
            )
            continue
        old_start = date.fromisoformat(old.effective_from)
        new_start = date.fromisoformat(successor.effective_from)
        if new_start < old_start:
            problems.append(f"{pack_id}: {successor.version} starts before {old.version}")
        elif new_start == old_start:
            # A same-start release replaces the old one outright: the old window is
            # either left untouched or closed the day before, never open past it.
            allowed = {None, (new_start - timedelta(days=1)).isoformat()}
            if old.effective_to not in allowed:
                problems.append(
                    f"{pack_id}: {old.version} shares its window with {successor.version} "
                    f"but ends {old.effective_to}"
                )
        elif old.effective_to is None:
            problems.append(
                f"{pack_id}: {old.version} is still open-ended; "
                f"it must end the day before {successor.version} starts"
            )
        elif date.fromisoformat(old.effective_to) != new_start - timedelta(days=1):
            problems.append(
                f"{pack_id}: {old.version} ends {old.effective_to}, "
                f"not the day before {successor.version} starts"
            )
    return problems


def check(ledger: list[LedgerEntry], pack_paths: list[str | Path]) -> list[str]:
    """Problems between the ledger and the pack files now on disk (empty = clean)."""
    problems: list[str] = []
    current = {(e.pack_id, e.version): e for e in map(entry_for, pack_paths)}
    for old in ledger:
        now = current.get((old.pack_id, old.version))
        if now is None:
            problems.append(f"{old.pack_id}@{old.version} is in the ledger but its file is gone")
        elif now.sha256 != old.sha256:
            problems.append(f"{old.pack_id}@{old.version} was edited after release")
    recorded = {(e.pack_id, e.version) for e in ledger}
    for key in current:
        if key not in recorded:
            problems.append(f"{key[0]}@{key[1]} is not in the ledger")
    by_pack: dict[str, list[LedgerEntry]] = {}
    for entry in ledger:
        by_pack.setdefault(entry.pack_id, []).append(entry)
    for versions in by_pack.values():
        problems.extend(_chain_problems(versions))
    return problems
