"""Dated, sourced rule packs for accounting and tax.

A pack is data, not code: rates, rules, and the source each one rests on. A
pack that cannot name its source, its version, its effective window, or that
it needs professional review is refused at load time, because a tax rate with
no source is a guess wearing a number's clothes.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

from omni.fiscal.money import MoneyError, as_decimal
from omni.rules.approval import ApprovalState, approval_flag, approval_of

__all__ = ["PackError", "Rate", "RulePack", "load_pack", "rate_on"]

REVIEW_FLAG = "تحتاج مراجعة مهني"
SEMVER_DOTS = 2
SHA256_HEX_LENGTH = 64


class PackError(ValueError):
    """Raised when a rule pack is incomplete, unsourced or self-contradictory."""


@dataclass(frozen=True)
class Rate:
    """One dated rate in a pack."""

    kind: str
    rate: Decimal
    start: date
    end: date | None
    source_id: str
    citation: str
    note_ar: str = ""

    def covers(self, day: date) -> bool:
        """True when this rate applies on ``day``."""
        return self.start <= day and (self.end is None or day <= self.end)

    def to_dict(self) -> dict[str, Any]:
        """Canonical, JSON-safe form."""
        return {
            "kind": self.kind,
            "rate": str(self.rate),
            "from": self.start.isoformat(),
            "to": self.end.isoformat() if self.end else None,
            "source_id": self.source_id,
            "citation": self.citation,
            "note_ar": self.note_ar,
        }


@dataclass(frozen=True)
class RulePack:
    """A loaded, validated pack."""

    pack_id: str
    version: str
    jurisdiction: str
    title_ar: str
    effective_from: date
    effective_to: date | None
    review_required: bool
    sources: Mapping[str, Mapping[str, Any]]
    rates: tuple[Rate, ...]
    rules: tuple[Mapping[str, Any], ...]
    unsourced_items: tuple[Mapping[str, Any], ...]
    #: The qualified professional who signed the pack off, ``None`` until one does.
    #: A pack with no reviewer still answers, and every answer it gives is stamped
    #: ``approval_flag`` so the reader sees that nobody has approved it.
    reviewed_by: str | None = None
    #: The pack file as it was read, so a caller that needs a block this dataclass
    #: does not model (brackets, thresholds, bands) reads the file the pack came
    #: from and not whatever file happens to sit at the default path.
    raw: Mapping[str, Any] = field(default_factory=dict)

    def rate_on(self, kind: str, day: date) -> Rate:
        """The rate of ``kind`` that applies on ``day``.

        A day covered by no rate, or by more than one, is refused: a gap means
        the pack cannot answer, and an overlap means two rates disagree.
        """
        hits = [rate for rate in self.rates if rate.kind == kind and rate.covers(day)]
        if not hits:
            raise PackError(f"pack {self.pack_id} has no {kind!r} rate covering {day.isoformat()}")
        if len(hits) > 1:
            raise PackError(
                f"pack {self.pack_id} has {len(hits)} {kind!r} rates covering {day.isoformat()}: "
                + ", ".join(rate.start.isoformat() for rate in hits)
            )
        return hits[0]

    def source(self, source_id: str) -> Mapping[str, Any]:
        """The source record for ``source_id``, refusing an unknown one."""
        if source_id not in self.sources:
            raise PackError(f"pack {self.pack_id} cites unknown source {source_id!r}")
        return self.sources[source_id]

    def citations(self) -> tuple[tuple[str, str], ...]:
        """The ``(source id, document hash)`` pairs this pack rests on.

        This is the shape :func:`omni.rules.jurisdictions.check_citations` reads,
        so the registry check needs no knowledge of how a pack file is laid out.
        """
        return tuple(
            (source_id, str(source["document_sha256"]))
            for source_id, source in sorted(self.sources.items())
        )

    @property
    def is_approved(self) -> bool:
        """True only when a named professional reviewed this pack."""
        return approval_of(self.reviewed_by) is ApprovalState.REVIEWED

    @property
    def approval_flag(self) -> str:
        """The Arabic words for an unreviewed pack, empty once someone signs it."""
        return approval_flag(approval_of(self.reviewed_by), lang="ar")

    def to_dict(self) -> dict[str, Any]:
        """Canonical, JSON-safe form, with the review and approval flags spelled out."""
        return {
            "pack_id": self.pack_id,
            "version": self.version,
            "jurisdiction": self.jurisdiction,
            "title_ar": self.title_ar,
            "effective_from": self.effective_from.isoformat(),
            "effective_to": self.effective_to.isoformat() if self.effective_to else None,
            "review_required": self.review_required,
            "review_flag": REVIEW_FLAG if self.review_required else "",
            "reviewed_by": self.reviewed_by,
            "approval_flag": self.approval_flag,
            "rates": [rate.to_dict() for rate in self.rates],
            "rules": [dict(rule) for rule in self.rules],
            "sources": {key: dict(value) for key, value in self.sources.items()},
            "unsourced_items": [dict(item) for item in self.unsourced_items],
        }


def _day(value: Any, *, field: str) -> date:
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value))
    except (TypeError, ValueError) as exc:
        raise PackError(f"{field} is not an ISO date: {value!r}") from exc


def _require(mapping: Mapping[str, Any], key: str, *, where: str) -> Any:
    if key not in mapping or mapping[key] in (None, ""):
        raise PackError(f"{where} is missing {key!r}")
    return mapping[key]


def load_pack(  # noqa: PLR0912, PLR0915 - one branch per refusal
    path: str | Path,
) -> RulePack:
    """Read and validate a pack file.

    Refuses a pack with no version, no effective date, no sources, a rate
    outside 0 to 1, a rate citing a source the pack does not carry, a source
    with no document hash or fetch date, or a pack that does not declare that
    a professional must review it.
    """
    file_path = Path(path)
    try:
        raw = json.loads(file_path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise PackError(f"cannot read pack file {file_path}: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise PackError(f"pack file {file_path} is not valid JSON: {exc}") from exc
    if not isinstance(raw, dict):
        raise PackError(f"pack file {file_path} must contain a JSON object")

    where = f"pack {raw.get('pack_id', file_path.name)}"
    pack_id = str(_require(raw, "pack_id", where=where))
    version = str(_require(raw, "version", where=where))
    if version.count(".") != SEMVER_DOTS:
        raise PackError(f"{where} version {version!r} is not major.minor.patch")
    jurisdiction = str(_require(raw, "jurisdiction", where=where))
    title_ar = str(_require(raw, "title_ar", where=where))
    effective_from = _day(_require(raw, "effective_from", where=where), field="effective_from")
    effective_to = raw.get("effective_to")
    if raw.get("review_required") is not True:
        raise PackError(
            f"{where} must declare review_required true; a pack without review is not shippable"
        )

    raw_sources = _require(raw, "sources", where=where)
    if not isinstance(raw_sources, list) or not raw_sources:
        raise PackError(f"{where} has no sources")
    sources: dict[str, Mapping[str, Any]] = {}
    for index, source in enumerate(raw_sources):
        if not isinstance(source, dict):
            raise PackError(f"{where} source {index} is not an object")
        source_id = str(_require(source, "id", where=f"{where} source {index}"))
        for key in ("url", "citation", "fetched_at", "document_sha256"):
            _require(source, key, where=f"{where} source {source_id}")
        digest = str(source["document_sha256"])
        if len(digest) != SHA256_HEX_LENGTH or any(
            char not in "0123456789abcdef" for char in digest
        ):
            raise PackError(
                f"{where} source {source_id} document_sha256 is not a lowercase SHA-256"
            )
        sources[source_id] = source

    raw_rates = _require(raw, "rates", where=where)
    rates: list[Rate] = []
    for index, entry in enumerate(raw_rates):
        if not isinstance(entry, dict):
            raise PackError(f"{where} rate {index} is not an object")
        kind = str(_require(entry, "kind", where=f"{where} rate {index}"))
        try:
            value = as_decimal(entry.get("rate"), field=f"{where} rate {kind}")
        except MoneyError as exc:
            raise PackError(str(exc)) from exc
        if not (Decimal("0") <= value <= Decimal("1")):
            raise PackError(f"{where} rate {kind} is {value}, outside 0 to 1")
        source_id = str(_require(entry, "source_id", where=f"{where} rate {kind}"))
        if source_id not in sources:
            raise PackError(f"{where} rate {kind} cites unknown source {source_id!r}")
        start = _day(_require(entry, "from", where=f"{where} rate {kind}"), field="from")
        end_raw = entry.get("to")
        end = _day(end_raw, field="to") if end_raw else None
        if end is not None and end < start:
            raise PackError(f"{where} rate {kind} ends before it starts")
        rates.append(
            Rate(
                kind=kind,
                rate=value,
                start=start,
                end=end,
                source_id=source_id,
                citation=str(entry.get("citation", "")),
                note_ar=str(entry.get("note_ar", "")),
            )
        )

    rules = tuple(raw.get("rules") or ())
    for index, rule in enumerate(rules):
        if not isinstance(rule, dict):
            raise PackError(f"{where} rule {index} is not an object")
        source_id = str(_require(rule, "source_id", where=f"{where} rule {index}"))
        if source_id not in sources:
            raise PackError(
                f"{where} rule {rule.get('rule_id', index)} cites unknown source {source_id!r}"
            )
    unsourced = tuple(raw.get("unsourced_items") or ())
    reviewer_raw = raw.get("reviewed_by")
    if reviewer_raw is not None and not str(reviewer_raw).strip():
        raise PackError(
            f"{where} reviewed_by is blank; leave the key out until a named professional signs"
        )
    reviewed_by = str(reviewer_raw).strip() if reviewer_raw is not None else None

    return RulePack(
        pack_id=pack_id,
        version=version,
        jurisdiction=jurisdiction,
        title_ar=title_ar,
        effective_from=effective_from,
        effective_to=_day(effective_to, field="effective_to") if effective_to else None,
        review_required=True,
        sources=sources,
        rates=tuple(rates),
        rules=rules,
        unsourced_items=unsourced,
        reviewed_by=reviewed_by,
        raw=raw,
    )


def rate_on(pack: RulePack, kind: str, day: date) -> Decimal:
    """The rate of ``kind`` on ``day`` as a Decimal, for arithmetic."""
    return pack.rate_on(kind, day).rate
