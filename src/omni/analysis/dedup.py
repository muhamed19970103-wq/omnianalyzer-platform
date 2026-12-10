"""Exact and fuzzy duplicate detection, with a Rust backend and a Python fallback.

Two layers of work. The key layer is Arabic-aware: every value is folded with
``omni.rules.normalize.fold`` before comparison, so «أحمد» and «احمد» meet on one
key. The scoring layer is character similarity (Jaro-Winkler), computed by the
compiled ``omni_dedup`` extension when it is installed and by the Python port
below when it is not. Both produce the same numbers; the extension is faster.

Every match carries its reasons, because "these two records look alike" is not an
audit finding until someone can see why.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Any, Literal

from omni.rules.normalize import fold

Backend = Literal["rust", "python"]


_rust: Any
try:  # pragma: no cover - the fallback path runs only without the wheel
    import omni_dedup
except ImportError:  # pragma: no cover
    _rust = None
else:
    _rust = omni_dedup

#: Below this Jaro score the Winkler prefix bonus is not applied, as in the
#: original definition; above it, a shared prefix raises the score.
_WINKLER_BONUS_FLOOR = 0.7
#: How many pairwise comparisons the pure-Python scoring path will make before it
#: refuses. The cost of a pair is two short strings, so five million comparisons is
#: a few seconds; a hundred million is not a wait a user can sit through, and a
#: frozen window is worse than a message that names the size.
MAX_COMPARISONS = 5_000_000

#: A score at or above this is reported as near-identical text.
_NEAR_IDENTICAL = 0.99
#: A score at or above this is reported as similar text.
_SIMILAR = 0.9


def backend() -> Backend:
    """Which similarity backend is in use on this machine."""
    return "rust" if _rust is not None else "python"


def _chars(text: str) -> list[str]:
    """The string as a list of characters."""
    return list(text)


def _jaro(a: Sequence[str], b: Sequence[str]) -> float:
    """Jaro similarity over two character sequences."""
    if not a and not b:
        return 1.0
    if not a or not b:
        return 0.0
    window = max(len(a), len(b)) // 2
    window = max(window - 1, 0)
    a_matched = [False] * len(a)
    b_matched = [False] * len(b)
    matches = 0
    for i, ca in enumerate(a):
        start = max(0, i - window)
        end = min(i + window + 1, len(b))
        for j in range(start, end):
            if not b_matched[j] and b[j] == ca:
                a_matched[i] = True
                b_matched[j] = True
                matches += 1
                break
    if matches == 0:
        return 0.0
    transpositions = 0
    k = 0
    for i, ca in enumerate(a):
        if not a_matched[i]:
            continue
        while not b_matched[k]:
            k += 1
        if ca != b[k]:
            transpositions += 1
        k += 1
    m = float(matches)
    t = float(transpositions // 2)
    return (m / len(a) + m / len(b) + (m - t) / m) / 3.0


def _levenshtein(a: Sequence[str], b: Sequence[str]) -> int:
    """Levenshtein distance between two character sequences."""
    if not a:
        return len(b)
    if not b:
        return len(a)
    previous = list(range(len(b) + 1))
    current = [0] * (len(b) + 1)
    for i, ca in enumerate(a):
        current[0] = i + 1
        for j, cb in enumerate(b):
            cost = 0 if ca == cb else 1
            current[j + 1] = min(previous[j + 1] + 1, current[j] + 1, previous[j] + cost)
        previous, current = current, previous
    return previous[len(b)]


def jaro_winkler(left: str, right: str) -> float:
    """Jaro-Winkler similarity between two strings, from 0 to 1."""
    if _rust is not None:
        return float(_rust.jaro_winkler(left, right))
    a = _chars(left)
    b = _chars(right)
    base = _jaro(a, b)
    if base <= _WINKLER_BONUS_FLOOR:
        return base
    prefix = 0
    for ca, cb in zip(a[:4], b[:4], strict=False):
        if ca != cb:
            break
        prefix += 1
    return base + prefix * 0.1 * (1.0 - base)


def similarity(left: str, right: str) -> float:
    """Normalised Levenshtein similarity: 1.0 identical, 0.0 nothing in common."""
    if _rust is not None:
        return float(_rust.similarity(left, right))
    a = _chars(left)
    b = _chars(right)
    longest = max(len(a), len(b))
    if longest == 0:
        return 1.0
    return 1.0 - _levenshtein(a, b) / longest


@dataclass(frozen=True, slots=True)
class Match:
    """Two values that look like the same thing, and why."""

    left: int
    right: int
    left_value: str
    right_value: str
    score: float
    folded_equal: bool
    reasons: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        """A JSON-ready view."""
        return {
            "left": self.left,
            "right": self.right,
            "left_value": self.left_value,
            "right_value": self.right_value,
            "score": round(self.score, 6),
            "folded_equal": self.folded_equal,
            "reasons": list(self.reasons),
        }


class TooManyComparisonsError(ValueError):
    """A comparison the scoring path refuses to start, with the size that caused it."""


@dataclass(frozen=True, slots=True)
class DuplicateReport:
    """Exact groups, fuzzy matches and the clusters they form."""

    values: int
    exact_groups: tuple[tuple[int, ...], ...] = ()
    matches: tuple[Match, ...] = ()
    clusters: tuple[tuple[int, ...], ...] = ()
    backend: Backend = "python"
    #: How many pairs were actually compared, and whether a blocking prefix was used.
    comparisons: int = 0
    block_prefix: int | None = None

    @property
    def exact_pairs(self) -> int:
        """How many extra rows the exact groups hold beyond one per group."""
        return sum(len(group) - 1 for group in self.exact_groups)

    def to_dict(self) -> dict[str, Any]:
        """A JSON-ready view."""
        return {
            "values": self.values,
            "backend": self.backend,
            "exact_groups": [list(group) for group in self.exact_groups],
            "exact_pairs": self.exact_pairs,
            "matches": [match.to_dict() for match in self.matches],
            "clusters": [list(cluster) for cluster in self.clusters],
            "comparisons": self.comparisons,
            "block_prefix": self.block_prefix,
        }


def exact_groups(values: Sequence[str]) -> tuple[tuple[int, ...], ...]:
    """Group indices whose folded values are identical, in first-seen order."""
    buckets: dict[str, list[int]] = {}
    for index, value in enumerate(values):
        buckets.setdefault(fold(value), []).append(index)
    return tuple(tuple(indices) for indices in buckets.values() if len(indices) > 1)


def _reasons(left: str, right: str, score: float) -> tuple[str, ...]:
    """The written reasons a pair is reported."""
    out: list[str] = []
    if left == right:
        out.append("identical text")
    elif fold(left) == fold(right):
        out.append("identical after Arabic folding (hamza, diacritics, digits)")
    if score >= _NEAR_IDENTICAL:
        out.append("character similarity 0.99 or above")
    elif score >= _SIMILAR:
        out.append("character similarity 0.90 or above")
    if len(left) != len(right):
        out.append(f"length differs by {abs(len(left) - len(right))} characters")
    return tuple(out)


def _pair_count(size: int) -> int:
    """How many distinct pairs a full comparison of ``size`` values holds."""
    return size * (size - 1) // 2


def _refuse_if_too_large(size: int, block_prefix: int | None) -> None:
    """Refuse a comparison too large to finish, naming the size and the way forward."""
    if block_prefix is not None:
        return
    pairs = _pair_count(size)
    if pairs <= MAX_COMPARISONS:
        return
    raise TooManyComparisonsError(
        f"{size} values need {pairs} pairwise comparisons, above the {MAX_COMPARISONS} "
        f"the Python scoring path will make; pass block_prefix to compare only values that "
        f"share their first characters, or install the compiled omni_dedup extension"
    )


def _python_pairs(
    folded: Sequence[str],
    *,
    threshold: float,
    same_length_only: bool,
    block_prefix: int | None,
    max_comparisons: int,
) -> list[tuple[int, int, float]]:
    """Score pairs in Python, inside the declared work cap and blocking prefix."""
    _refuse_if_too_large(len(folded), block_prefix)
    if block_prefix is None:
        groups = [list(range(len(folded)))]
    else:
        buckets: dict[str, list[int]] = {}
        for index, value in enumerate(folded):
            buckets.setdefault(value[:block_prefix], []).append(index)
        groups = list(buckets.values())
    out: list[tuple[int, int, float]] = []
    compared = 0
    for group in groups:
        if compared + _pair_count(len(group)) > max_comparisons:
            raise TooManyComparisonsError(
                f"the comparison needs more than {max_comparisons} pairs; "
                f"a shorter block_prefix keeps the work bounded"
            )
        for position, left in enumerate(group):
            for right in group[position + 1 :]:
                compared += 1
                if same_length_only and len(folded[left]) != len(folded[right]):
                    continue
                score = jaro_winkler(folded[left], folded[right])
                if score >= threshold:
                    out.append((left, right, score))
    return out


def fuzzy_matches(
    values: Sequence[str],
    *,
    threshold: float = 0.9,
    same_length_only: bool = False,
    use_rust_pairs: bool = True,
    block_prefix: int | None = None,
    max_comparisons: int = MAX_COMPARISONS,
) -> tuple[Match, ...]:
    """Every pair of distinct indices whose folded values score at or above the threshold.

    ``block_prefix`` compares only values whose folded text shares its first
    ``block_prefix`` characters. That is what makes a large column finish: it also
    drops pairs that differ in their opening characters, so the recall it gives up is
    the caller's declared choice, not a silent one. Above ``max_comparisons`` pairs
    the Python path refuses with :class:`TooManyComparisonsError` rather than freezing.
    """
    if not 0.0 < threshold <= 1.0:
        raise ValueError("threshold must be in (0, 1]")
    if block_prefix is not None and block_prefix < 1:
        raise ValueError("block_prefix must be at least one character")
    folded = [fold(value) for value in values]
    candidates: list[tuple[int, int, float]] = []
    if use_rust_pairs and _rust is not None:
        candidates.extend(_rust.pairs_within(folded, threshold))
    else:
        candidates.extend(
            _python_pairs(
                folded,
                threshold=threshold,
                same_length_only=same_length_only,
                block_prefix=block_prefix,
                max_comparisons=max_comparisons,
            )
        )
    candidates.sort(key=lambda item: (-item[2], item[0], item[1]))
    return tuple(
        Match(
            left=left,
            right=right,
            left_value=values[left],
            right_value=values[right],
            score=score,
            folded_equal=folded[left] == folded[right],
            reasons=_reasons(values[left], values[right], score),
        )
        for left, right, score in candidates
    )


def clusters(size: int, matches: Iterable[Match]) -> tuple[tuple[int, ...], ...]:
    """Merge matches into clusters with union-find, so a chain becomes one group."""
    parent = list(range(size))

    def find(node: int) -> int:
        while parent[node] != node:
            parent[node] = parent[parent[node]]
            node = parent[node]
        return node

    for match in matches:
        left, right = find(match.left), find(match.right)
        if left != right:
            parent[right] = left
    groups: dict[int, list[int]] = {}
    for node in range(size):
        groups.setdefault(find(node), []).append(node)
    return tuple(tuple(group) for group in groups.values() if len(group) > 1)


def find_duplicates(
    values: Sequence[str],
    *,
    threshold: float = 0.9,
    use_rust_pairs: bool = True,
    block_prefix: int | None = None,
    max_comparisons: int = MAX_COMPARISONS,
) -> DuplicateReport:
    """Exact groups, fuzzy matches and clusters over one column of values.

    ``comparisons`` on the report is the number of pairs the scoring actually
    looked at, so the cost of the answer is visible beside it.
    """
    matches = fuzzy_matches(
        values,
        threshold=threshold,
        use_rust_pairs=use_rust_pairs,
        block_prefix=block_prefix,
        max_comparisons=max_comparisons,
    )
    return DuplicateReport(
        values=len(values),
        exact_groups=exact_groups(values),
        matches=matches,
        clusters=clusters(len(values), matches),
        backend=backend(),
        comparisons=(
            _pair_count(len(values))
            if block_prefix is None
            else _blocked_pairs(values, block_prefix)
        ),
        block_prefix=block_prefix,
    )


def _blocked_pairs(values: Sequence[str], block_prefix: int) -> int:
    """How many pairs a blocking prefix actually compares."""
    buckets: dict[str, int] = {}
    for value in values:
        key = fold(value)[:block_prefix]
        buckets[key] = buckets.get(key, 0) + 1
    return sum(_pair_count(size) for size in buckets.values())
