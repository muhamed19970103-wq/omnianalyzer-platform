"""Where every number in a report comes from, and a link a reader can follow.

A provenance reference names the saved source file, its SHA-256, the page the
figure was read from, and the quoted line. A reference is only usable if the
file is on disk with that hash, so a link cannot point at nothing.
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path, PurePath, PurePosixPath, PureWindowsPath
from typing import Any

__all__ = [
    "ProvenanceError",
    "ProvenanceIndex",
    "ProvenanceRef",
    "file_sha256",
]

SHA256_HEX_LENGTH = 64


class ProvenanceError(ValueError):
    """A number carries no usable evidence."""


def posix_path(value: str | PurePath) -> str:
    r"""A path the way it is written into a report: forward slashes, always.

    ``str(Path(...))`` gives backslashes on Windows, so a report built there
    carried `docs\\sources\\nist-sp811-2008.pdf` while the stored reference and
    every link said `docs/sources/...`. A path inside a report is a reference,
    not a file name the local shell will use, so it is serialised the same way
    on every platform.
    """
    text = str(value)
    if "\\" in text:
        return PureWindowsPath(text).as_posix()
    return PurePosixPath(text).as_posix()


def file_sha256(path: str | Path) -> str:
    """The SHA-256 of a file, read in blocks so a large source still hashes."""
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


@dataclass(frozen=True)
class ProvenanceRef:
    """One sourced figure: which file, which page, which line, which hash."""

    source_id: str
    path: str
    sha256: str
    page: int | None = None
    quote: str = ""
    anchor: str = ""
    #: الاسم اللي القارئ يشوفه في التقرير. الـid للّينك والهاش، والعنوان للورق.
    title: str = ""

    def __post_init__(self) -> None:
        """Refuse a reference that cannot be checked."""
        if not self.source_id.strip():
            raise ProvenanceError("a provenance reference needs a source_id")
        if not self.path.strip():
            raise ProvenanceError(f"{self.source_id}: no path")
        # One form for every report, on every platform: the link and the stored
        # reference have to agree, and Windows writes `\\` where the rest of the
        # world writes `/`.
        object.__setattr__(self, "path", posix_path(self.path))
        digest = self.sha256.lower()
        if len(digest) != SHA256_HEX_LENGTH or any(
            character not in "0123456789abcdef" for character in digest
        ):
            raise ProvenanceError(f"{self.source_id}: sha256 is not 64 hexadecimal characters")
        if self.page is not None and self.page < 1:
            raise ProvenanceError(f"{self.source_id}: page must be 1 or more")

    @property
    def fragment(self) -> str:
        """The part of the link after the path: a page anchor, else a named one."""
        if self.page is not None:
            return f"#page={self.page}"
        return f"#{self.anchor}" if self.anchor else ""

    def href(self, *, base: str = "") -> str:
        """A click-through link, relative to ``base`` unless one is given."""
        prefix = base.rstrip("/") + "/" if base else ""
        return f"{prefix}{self.path}{self.fragment}"

    def verify(self, root: str | Path) -> None:
        """Refuse a reference whose file is missing or has a different hash."""
        target = Path(root) / self.path
        if not target.is_file():
            raise ProvenanceError(f"{self.source_id}: {self.path} is not on disk")
        actual = file_sha256(target)
        if actual != self.sha256.lower():
            raise ProvenanceError(
                f"{self.source_id}: {self.path} hashes to {actual[:16]}…, not {self.sha256[:16]}…"
            )

    def to_dict(self) -> dict[str, Any]:
        """Canonical, JSON-safe form."""
        payload: dict[str, Any] = {
            "source_id": self.source_id,
            "path": self.path,
            "sha256": self.sha256,
            "page": self.page,
            "quote": self.quote,
            # The anchor is what a link without a page ends with. It was left out,
            # so a report reopened from its own file lost that part of every link.
            "anchor": self.anchor,
            "href": self.href(),
        }
        if self.title:
            payload["title"] = self.title
        return payload


class ProvenanceIndex:
    """Every reference a report uses, checked once and listed once."""

    def __init__(self, root: str | Path = ".") -> None:
        """Hold the root the relative paths are read from."""
        self.root = Path(root)
        self._refs: dict[str, ProvenanceRef] = {}

    def add(self, ref: ProvenanceRef) -> ProvenanceRef:
        """Record a reference, refusing two different hashes for one id."""
        existing = self._refs.get(ref.source_id)
        if existing is not None and existing.sha256 != ref.sha256:
            raise ProvenanceError(f"{ref.source_id} is recorded twice with different hashes")
        self._refs[ref.source_id] = ref
        return ref

    def get(self, source_id: str) -> ProvenanceRef:
        """One reference by id, refusing an unknown id."""
        try:
            return self._refs[source_id]
        except KeyError as exc:
            raise ProvenanceError(f"unknown source {source_id!r}") from exc

    def __len__(self) -> int:
        """How many distinct sources the report cites."""
        return len(self._refs)

    def verify_all(self) -> tuple[ProvenanceRef, ...]:
        """Check every reference against the files on disk."""
        for ref in self._refs.values():
            ref.verify(self.root)
        return tuple(self._refs.values())

    def to_dicts(self) -> list[dict[str, Any]]:
        """The appendix rows, sorted by source id so the list is stable."""
        return [self._refs[key].to_dict() for key in sorted(self._refs)]

    @classmethod
    def from_refs(cls, refs: Iterable[ProvenanceRef], root: str | Path = ".") -> ProvenanceIndex:
        """Build an index from references already constructed."""
        index = cls(root)
        for ref in refs:
            index.add(ref)
        return index

    @classmethod
    def from_mapping(
        cls, raw: Mapping[str, Mapping[str, Any]], root: str | Path = "."
    ) -> ProvenanceIndex:
        """Build an index from a mapping of id to fields."""
        index = cls(root)
        for source_id, fields in raw.items():
            index.add(
                ProvenanceRef(
                    source_id=source_id,
                    path=str(fields["path"]),
                    sha256=str(fields["sha256"]),
                    page=int(fields["page"]) if fields.get("page") is not None else None,
                    quote=str(fields.get("quote", "")),
                    anchor=str(fields.get("anchor", "")),
                    title=str(fields.get("title", "")),
                )
            )
        return index
