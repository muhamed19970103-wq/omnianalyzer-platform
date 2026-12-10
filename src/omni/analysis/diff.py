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
    #: Keys that appear more than once on either side, so the key is not unique.
    duplicate_keys: tuple[str, ...] = ()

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
            "duplicate_keys": list(self.duplicate_keys),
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


def _grouped(rows: Sequence[Mapping[str, Any]], key: str) -> dict[str, list[Mapping[str, Any]]]:
    """Rows by key, keeping every row when a key repeats.

    A keyed diff over a dictionary dropped the earlier rows of a repeated key, so a
    ledger that holds the same document number twice compared only its last row and
    reported the table as unchanged.
    """
    grouped: dict[str, list[Mapping[str, Any]]] = {}
    for row in rows:
        grouped.setdefault(str(row[key]), []).append(row)
    return grouped


def _fingerprint(row: Mapping[str, Any]) -> tuple[tuple[str, str], ...]:
    """A row's content, comparable across versions and independent of field order."""
    return tuple(sorted((name, repr(value)) for name, value in row.items()))


def _pair_rows(
    old_rows: list[Mapping[str, Any]], new_rows: list[Mapping[str, Any]]
) -> tuple[int, list[tuple[Mapping[str, Any], Mapping[str, Any]]], int, int]:
    """Pair identical rows first, then pair what is left, and count the surplus.

    Returns the number of identical pairs, the pairs left to compare field by
    field, and how many rows were left over on each side.
    """
    remaining_new = list(new_rows)
    remaining_old: list[Mapping[str, Any]] = []
    identical = 0
    for row in old_rows:
        fingerprint = _fingerprint(row)
        match = next(
            (
                index
                for index, other in enumerate(remaining_new)
                if _fingerprint(other) == fingerprint
            ),
            None,
        )
        if match is None:
            remaining_old.append(row)
            continue
        remaining_new.pop(match)
        identical += 1
    pairs = list(zip(remaining_old, remaining_new, strict=False))
    paired = len(pairs)
    return identical, pairs, len(remaining_old) - paired, len(remaining_new) - paired


def diff_rows(
    before: Sequence[Mapping[str, Any]],
    after: Sequence[Mapping[str, Any]],
    *,
    key: str,
) -> TableDiff:
    """Compare two versions of a table by key, naming every changed field.

    A key that repeats is compared row by row rather than collapsed: the rows are
    matched on content first, the rest are paired in order and reported as changes,
    and anything left over is an addition or a removal. Keys that are not unique are
    named in ``duplicate_keys`` so a caller can tell that the key alone does not
    identify a row.
    """
    old = _grouped(before, key)
    new = _grouped(after, key)
    added: list[str] = []
    removed: list[str] = []
    changed: list[RowChange] = []
    unchanged = 0
    duplicates: list[str] = []
    for identifier in sorted(set(old) | set(new)):
        old_rows = old.get(identifier, [])
        new_rows = new.get(identifier, [])
        if len(old_rows) > 1 or len(new_rows) > 1:
            duplicates.append(identifier)
        identical, pairs, missing, extra = _pair_rows(old_rows, new_rows)
        unchanged += identical
        for old_row, new_row in pairs:
            fields = set(old_row) | set(new_row)
            changes = tuple(
                FieldChange(name, old_row.get(name), new_row.get(name))
                for name in sorted(fields)
                if name != key and old_row.get(name) != new_row.get(name)
            )
            if changes:
                changed.append(RowChange(identifier, changes))
            else:
                unchanged += 1
        removed.extend([identifier] * missing)
        added.extend([identifier] * extra)
    return TableDiff(
        added=tuple(sorted(added)),
        removed=tuple(sorted(removed)),
        changed=tuple(changed),
        unchanged=unchanged,
        duplicate_keys=tuple(duplicates),
    )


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
