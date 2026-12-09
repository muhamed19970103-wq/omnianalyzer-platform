"""Two-version comparison for tables and text, with a digest per version.

A row diff is keyed: a row is added, removed, or changed on named fields. A text
diff counts inserted and deleted lines and keeps the unified diff, so a reviewer
can read exactly what moved between two versions of the same file.
"""

from __future__ import annotations

import difflib
import hashlib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass(frozen=True, slots=True)
class FieldChange:
    """One field that changed between two versions of a row."""

    name: str
    before: Any
    after: Any

    def to_dict(self) -> dict[str, Any]:
        """A JSON-ready view."""
        return {"name": self.name, "before": self.before, "after": self.after}


@dataclass(frozen=True, slots=True)
class RowChange:
    """One row that changed, with the fields that moved."""

    key: str
    changes: tuple[FieldChange, ...] = field(default_factory=tuple)

    def to_dict(self) -> dict[str, Any]:
        """A JSON-ready view."""
        return {"key": self.key, "changes": [change.to_dict() for change in self.changes]}


@dataclass(frozen=True, slots=True)
class TableDiff:
    """What moved between two versions of a table."""

    added: tuple[str, ...] = ()
    removed: tuple[str, ...] = ()
    changed: tuple[RowChange, ...] = ()
    unchanged: int = 0

    @property
    def total_changes(self) -> int:
        """How many rows were added, removed or changed."""
        return len(self.added) + len(self.removed) + len(self.changed)

    def to_dict(self) -> dict[str, Any]:
        """A JSON-ready view."""
        return {
            "added": list(self.added),
            "removed": list(self.removed),
            "changed": [change.to_dict() for change in self.changed],
            "unchanged": self.unchanged,
            "total_changes": self.total_changes,
        }


@dataclass(frozen=True, slots=True)
class TextDiff:
    """What moved between two versions of a text."""

    inserted_lines: int
    deleted_lines: int
    unified: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        """A JSON-ready view."""
        return {
            "inserted_lines": self.inserted_lines,
            "deleted_lines": self.deleted_lines,
            "unified": list(self.unified),
        }


def digest(path: str | Path) -> str:
    """The SHA-256 of a file, as evidence that the bytes compared are the bytes read."""
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def diff_rows(
    before: Sequence[Mapping[str, Any]],
    after: Sequence[Mapping[str, Any]],
    *,
    key: str,
) -> TableDiff:
    """Compare two versions of a table by key, naming every changed field."""
    old = {str(row[key]): row for row in before}
    new = {str(row[key]): row for row in after}
    added = tuple(sorted(set(new) - set(old)))
    removed = tuple(sorted(set(old) - set(new)))
    changed: list[RowChange] = []
    unchanged = 0
    for identifier in sorted(set(old) & set(new)):
        fields = set(old[identifier]) | set(new[identifier])
        changes = tuple(
            FieldChange(name, old[identifier].get(name), new[identifier].get(name))
            for name in sorted(fields)
            if name != key and old[identifier].get(name) != new[identifier].get(name)
        )
        if changes:
            changed.append(RowChange(identifier, changes))
        else:
            unchanged += 1
    return TableDiff(added=added, removed=removed, changed=tuple(changed), unchanged=unchanged)


def diff_text(before: str, after: str) -> TextDiff:
    """Compare two texts line by line and keep the unified diff."""
    old_lines = before.splitlines()
    new_lines = after.splitlines()
    inserted = 0
    deleted = 0
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, old_lines, new_lines).get_opcodes():
        if tag in {"replace", "delete"}:
            deleted += i2 - i1
        if tag in {"replace", "insert"}:
            inserted += j2 - j1
    unified = tuple(
        difflib.unified_diff(old_lines, new_lines, fromfile="before", tofile="after", lineterm="")
    )
    return TextDiff(inserted_lines=inserted, deleted_lines=deleted, unified=unified)
