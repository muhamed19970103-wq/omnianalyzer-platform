"""The official-source registry of a jurisdiction, and the check that a pack cites it.

``rules/jurisdictions/<ISO alpha-2>/SOURCES.md`` is the one place that says which
documents a jurisdiction may rest a rule on: an id, the document, who published
it, the local copy, and the SHA-256 of its bytes. A pack that cites a source the
registry does not carry, or cites it with a different hash, is resting on
something nobody recorded, so the check names it instead of letting it through.

The parser is deliberately strict. A row becomes a source only when its first
cell is a backticked id; a sentence that happens to sit in a table is not a
document. A row whose hash cell holds no 64-hex digest is still read, and it is
reported as a source with no hash rather than quietly dropped: the registry
promises that every rule rests on bytes, and a row that cannot keep that promise
has to be visible.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from omni.core.exceptions import OmniError

__all__ = [
    "CitationCheck",
    "JurisdictionRegistry",
    "RegistryError",
    "RegistrySource",
    "check_citations",
    "citation_problems",
    "load_registry",
    "registry_codes",
]

#: Where the registries live, relative to the repository root.
REGISTRY_ROOT: Final[str] = "rules/jurisdictions"

#: The file every jurisdiction directory must carry.
SOURCES_NAME: Final[str] = "SOURCES.md"

#: A source row: a table line whose first cell is a backticked lower-case id.
_SOURCE_ROW: Final[re.Pattern[str]] = re.compile(r"^\|\s*`([a-z][a-z0-9-]{1,79})`\s*\|")

#: A digest, anywhere in the hash cell.
_SHA256: Final[re.Pattern[str]] = re.compile(r"\b[0-9a-f]{64}\b")

#: A table row in the section that lists what could not be verified.
_UNVERIFIED_ROW: Final[re.Pattern[str]] = re.compile(r"^\|")

#: ISO 3166-1 alpha-2, the same shape ``Jurisdiction.country_code`` enforces.
_COUNTRY_CODE: Final[re.Pattern[str]] = re.compile(r"^[A-Z]{2}$")

#: The fewest cells a table row can have and still be a row: two, the ends excluded.
_MIN_ROW_CELLS: Final[int] = 2

#: The cells of a source row, from its id to its digest.
_SOURCE_CELLS: Final[int] = 6

#: The section of ``SOURCES.md`` that holds the hashed documents.
_SOURCES_SECTION: Final[int] = 1

#: The section that holds what could not be verified.
_UNVERIFIED_SECTION: Final[int] = 2


class RegistryError(OmniError):
    """Raised when a jurisdiction's source registry is missing or unreadable."""

    def __init__(self, message: str, *, path: str | None = None, detail: str | None = None) -> None:
        """Attach the file path and the reason the registry cannot be used."""
        context: dict[str, object] = {}
        if path is not None:
            context["path"] = path
        if detail is not None:
            context["detail"] = detail
        super().__init__(message, code="OMNI-RULES-002", context=context)


@dataclass(frozen=True)
class RegistrySource:
    """One document the registry vouches for, as the row records it."""

    source_id: str
    document: str
    publisher: str
    url: str
    local_file: str
    sha256: str

    @property
    def has_hash(self) -> bool:
        """True when the row carries the digest of the bytes it stands for."""
        return bool(self.sha256)

    def to_dict(self) -> dict[str, object]:
        """Canonical, JSON-safe form."""
        return {
            "source_id": self.source_id,
            "document": self.document,
            "publisher": self.publisher,
            "url": self.url,
            "local_file": self.local_file,
            "sha256": self.sha256,
            "has_hash": self.has_hash,
        }


@dataclass(frozen=True)
class JurisdictionRegistry:
    """The sources one jurisdiction may cite, and what it could not verify."""

    country_code: str
    path: str
    sources: tuple[RegistrySource, ...]
    unverified: tuple[str, ...] = ()

    def source(self, source_id: str) -> RegistrySource | None:
        """The registered source with this id, or ``None`` when it is not there."""
        for candidate in self.sources:
            if candidate.source_id == source_id:
                return candidate
        return None

    def ids(self) -> tuple[str, ...]:
        """Every registered source id, in the order the file lists them."""
        return tuple(source.source_id for source in self.sources)

    def to_dict(self) -> dict[str, object]:
        """Canonical, JSON-safe form."""
        return {
            "country_code": self.country_code,
            "path": self.path,
            "sources": [source.to_dict() for source in self.sources],
            "unverified": list(self.unverified),
        }


@dataclass(frozen=True)
class CitationCheck:
    """What the registry says about one citation a pack makes."""

    source_id: str
    status: str  # "match", "not_registered", "hash_mismatch", "hash_absent"
    registered_sha256: str | None
    cited_sha256: str

    @property
    def ok(self) -> bool:
        """True only when the registry carries this id with this exact digest."""
        return self.status == "match"

    def to_dict(self) -> dict[str, object]:
        """Canonical, JSON-safe form."""
        return {
            "source_id": self.source_id,
            "status": self.status,
            "registered_sha256": self.registered_sha256,
            "cited_sha256": self.cited_sha256,
            "ok": self.ok,
        }


def _cells(line: str) -> list[str]:
    """The cells of a markdown table row, trimmed, without the empty ends."""
    parts = [cell.strip() for cell in line.strip().split("|")]
    return parts[1:-1] if len(parts) >= _MIN_ROW_CELLS else []


def _clean(cell: str) -> str:
    """A cell's text without the backticks that mark a code span."""
    return cell.replace("`", "").strip()


def load_registry(root: str | Path, country_code: str) -> JurisdictionRegistry:
    """Read one jurisdiction's ``SOURCES.md``.

    Raises:
        RegistryError: the country code is not ISO alpha-2, the directory or the
            file is missing, or the file lists no source row at all.
    """
    if not _COUNTRY_CODE.match(country_code):
        raise RegistryError(
            f"{country_code!r} is not an ISO 3166-1 alpha-2 country code",
            detail="the registry directory is named after the two upper-case letters of the code",
        )
    path = Path(root) / REGISTRY_ROOT / country_code / SOURCES_NAME
    if not path.is_file():
        raise RegistryError(
            f"jurisdiction {country_code} has no {SOURCES_NAME}",
            path=str(path),
            detail="a jurisdiction without a source registry may not carry a rule",
        )
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise RegistryError(
            "cannot read the source registry", path=str(path), detail=str(exc)
        ) from exc

    sources: list[RegistrySource] = []
    unverified: list[str] = []
    section = 0
    for line in text.splitlines():
        if line.startswith("## "):
            section += 1
            continue
        if section == _SOURCES_SECTION:
            row = _SOURCE_ROW.match(line.strip())
            if row is not None:
                sources.append(_source_from_row(row.group(1), _cells(line)))
        elif section == _UNVERIFIED_SECTION:
            name = _unverified_name(line)
            if name:
                unverified.append(name)
    if not sources:
        raise RegistryError(
            f"the registry for {country_code} lists no source row",
            path=str(path),
            detail="a source row is a table line whose first cell is a backticked id",
        )
    return JurisdictionRegistry(
        country_code=country_code,
        path=str(path),
        sources=tuple(sources),
        unverified=tuple(unverified),
    )


def _unverified_name(line: str) -> str:
    """The item named by a row of the unverified section, or ``""`` for a header row.

    The section is a table of gaps. Its rows are read by position, not by
    formatting: the file bolds different cells on different rows, and a reader
    that needs bold text to see the 405/2018 row would report the registry as
    complete when it is not.
    """
    if not _UNVERIFIED_ROW.match(line.strip()):
        return ""
    cells = _cells(line)
    if not cells:
        return ""
    first = cells[0]
    if first == "البند" or set(first) <= set("-: "):
        return ""
    return first.replace("**", "").replace("`", "").strip()


def _source_from_row(source_id: str, cells: list[str]) -> RegistrySource:
    """Build one source from the cells that follow its id.

    A short row is padded rather than read positionally: a table that lost its
    last cell is a row with no digest, which the check reports as ``hash_absent``
    instead of raising on an index nobody expected to be missing.
    """
    padded = [*cells, *([""] * _SOURCE_CELLS)][:_SOURCE_CELLS]
    _, document, publisher, url, local_file, hash_cell = padded
    digest = _SHA256.search(hash_cell)
    return RegistrySource(
        source_id=source_id,
        document=document,
        publisher=publisher,
        url=_clean(url),
        local_file=_clean(local_file),
        sha256=digest.group(0) if digest is not None else "",
    )


def check_citations(
    citations: Iterable[tuple[str, str]], registry: JurisdictionRegistry
) -> tuple[CitationCheck, ...]:
    """Check each ``(source id, document hash)`` a pack cites against the registry.

    A citation the registry does not carry is ``not_registered``; one it carries
    with a different digest is ``hash_mismatch``; one it carries with no digest of
    its own is ``hash_absent``. Only an exact id-and-digest pair is ``match``.
    """
    checks: list[CitationCheck] = []
    for source_id, cited in citations:
        registered = registry.source(source_id)
        if registered is None:
            checks.append(CitationCheck(source_id, "not_registered", None, cited))
        elif not registered.has_hash:
            checks.append(CitationCheck(source_id, "hash_absent", None, cited))
        elif registered.sha256 != cited:
            checks.append(CitationCheck(source_id, "hash_mismatch", registered.sha256, cited))
        else:
            checks.append(CitationCheck(source_id, "match", registered.sha256, cited))
    return tuple(checks)


def citation_problems(checks: Iterable[CitationCheck]) -> list[CitationCheck]:
    """The checks that are not a match, in the order they were made."""
    return [check for check in checks if not check.ok]


def registry_codes(root: str | Path) -> tuple[str, ...]:
    """Every country code that has a registry directory, in name order."""
    base = Path(root) / REGISTRY_ROOT
    if not base.is_dir():
        return ()
    return tuple(
        sorted(
            child.name
            for child in base.iterdir()
            if child.is_dir() and _COUNTRY_CODE.match(child.name)
        )
    )
