"""Account mapping from a client's chart to a standard chart.

Mapping is exact first: a code the map names is that account, full stop. Then
a normalised name, with Arabic diacritics, tatweel and alef forms folded, so
"الإيرادات" and "الايرادات" meet. Only then a token score, and a tie between
two candidates is reported as ambiguous instead of being broken by picking the
first one. An account nothing matches stays «غير محدد».
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

__all__ = ["UNMAPPED", "MappingEntry", "MappingResult", "map_accounts", "normalise"]

UNMAPPED = "غير محدد"
MIN_STEM_LENGTH = 5

_DIACRITICS = re.compile(r"[\u0617-\u061a\u064b-\u0652\u0670\u0640]")
_ALEF = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ى": "ي", "ة": "ه"})  # noqa: RUF001 - the letters are the point of the table


def normalise(text: str) -> str:
    """Fold an Arabic account name to a comparable form."""
    folded = text.strip().translate(_ALEF)
    folded = _DIACRITICS.sub("", folded)
    folded = re.sub(r"\s+", " ", folded)
    # Drop the Arabic definite article so "الايرادات" and "ايرادات" meet; the
    # two-letter prefix is only dropped when enough word is left to identify.
    tokens = [
        token[2:] if token.startswith("ال") and len(token) >= MIN_STEM_LENGTH else token
        for token in folded.split(" ")
    ]
    return " ".join(tokens).casefold()


@dataclass(frozen=True)
class MappingEntry:
    """One target account in the standard chart."""

    target: str
    code: str = ""
    names: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        """Canonical, JSON-safe form."""
        return {"target": self.target, "code": self.code, "names": list(self.names)}


@dataclass(frozen=True)
class MappingResult:
    """One account's mapping with how it was reached."""

    code: str
    name: str
    target: str
    method: str
    score: float
    candidates: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        """Canonical, JSON-safe form."""
        return {
            "code": self.code,
            "name": self.name,
            "target": self.target,
            "method": self.method,
            "score": round(self.score, 4),
            "candidates": list(self.candidates),
        }


def map_accounts(  # noqa: PLR0912 - one branch per mapping step
    accounts: Iterable[Mapping[str, Any]], entries: Iterable[Mapping[str, Any]]
) -> dict[str, Any]:
    """Map every account, and say how each mapping was reached."""
    targets = [
        MappingEntry(
            target=str(entry.get("target") or ""),
            code=str(entry.get("code") or ""),
            names=tuple(str(name) for name in entry.get("names") or ()),
        )
        for entry in entries
    ]
    if not targets:
        raise ValueError("no target accounts to map onto")
    by_code = {entry.code: entry for entry in targets if entry.code}

    results: list[MappingResult] = []
    for index, account in enumerate(accounts):
        code = str(account.get("code") or "")
        name = str(account.get("name") or "")
        if not code and not name:
            raise ValueError(f"account {index} has neither a code nor a name")
        if code and code in by_code:
            results.append(MappingResult(code, name, by_code[code].target, "code", 1.0))
            continue
        folded = normalise(name)
        exact = [
            entry for entry in targets if any(normalise(alias) == folded for alias in entry.names)
        ]
        if len(exact) == 1:
            results.append(MappingResult(code, name, exact[0].target, "name", 1.0))
            continue
        if len(exact) > 1:
            results.append(
                MappingResult(
                    code, name, UNMAPPED, "ambiguous", 1.0, tuple(entry.target for entry in exact)
                )
            )
            continue
        tokens = set(folded.split())
        scored: list[tuple[float, MappingEntry]] = []
        for entry in targets:
            best = 0.0
            for alias in entry.names:
                alias_tokens = set(normalise(alias).split())
                if not alias_tokens or not tokens:
                    continue
                overlap = len(tokens & alias_tokens) / len(tokens | alias_tokens)
                best = max(best, overlap)
            if best > 0:
                scored.append((best, entry))
        if not scored:
            results.append(MappingResult(code, name, UNMAPPED, "unmatched", 0.0))
            continue
        scored.sort(key=lambda item: item[0], reverse=True)
        top_score = scored[0][0]
        top = [entry for score, entry in scored if score == top_score]
        if len(top) > 1:
            results.append(
                MappingResult(
                    code,
                    name,
                    UNMAPPED,
                    "ambiguous",
                    top_score,
                    tuple(entry.target for entry in top),
                )
            )
        else:
            results.append(MappingResult(code, name, top[0].target, "tokens", top_score))
    return {
        "accounts": [item.to_dict() for item in results],
        "count": len(results),
        "unmapped": sum(1 for item in results if item.target == UNMAPPED),
    }
