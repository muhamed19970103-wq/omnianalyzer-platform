"""Arabic and English text analytics: tokens, frequencies, phrases and script.

The tokenizer works on the folded form of Arabic text, so «أحمد» and «احمد» count
as one token, and it keeps Arabic-Indic digits as digits. Language detection is a
script ratio, not a model: it says what alphabet the text is written in, and the
report never claims more than that.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from omni.rules.normalize import fold

#: Words that carry no topic in Arabic; removed only when the caller asks.
ARABIC_STOPWORDS = frozenset(
    {
        "في",
        "من",
        "على",
        "عن",
        "الى",
        "إلى",
        "مع",
        "هذا",
        "هذه",
        "ذلك",
        "تلك",
        "التي",
        "الذي",
        "كان",
        "كانت",
        "لم",
        "لن",
        "لا",
        "ما",
        "ان",
        "أن",
        "إن",
        "و",
        "أو",
        "او",
        "ثم",
        "كل",
        "بعض",
        "بين",
        "بعد",
        "قبل",
        "حتى",
        "قد",
    }
)
#: The English equivalent, kept small and documented rather than guessed.
ENGLISH_STOPWORDS = frozenset(
    {
        "the",
        "a",
        "an",
        "and",
        "or",
        "of",
        "to",
        "in",
        "on",
        "for",
        "with",
        "is",
        "are",
        "was",
        "were",
        "be",
        "been",
        "by",
        "at",
        "as",
        "that",
        "this",
        "these",
        "those",
        "it",
        "its",
        "from",
        "not",
        "no",
        "but",
    }
)

#: A phrase needs at least two tokens to be a phrase.
MIN_PHRASE_TOKENS = 2

_TOKEN = re.compile(r"[0-9A-Za-z\u0600-\u06FF]+")
#: Arabic letters only: the block also holds the Arabic-Indic digits, the comma and
#: the question mark, so a cell of numbers was counted as Arabic text.
_ARABIC_RANGE = re.compile(r"[\u0621-\u063A\u0641-\u064A]")
_LATIN_RANGE = re.compile(r"[A-Za-z]")


def tokenize(text: str, *, drop_stopwords: bool = False) -> list[str]:
    """Split text into tokens, folding Arabic letters and lowercasing Latin ones."""
    tokens = []
    for raw in _TOKEN.findall(text):
        token = fold(raw).lower()
        if drop_stopwords and (token in ARABIC_STOPWORDS or token in ENGLISH_STOPWORDS):
            continue
        tokens.append(token)
    return tokens


def word_frequencies(tokens: Sequence[str], *, top: int = 10) -> tuple[tuple[str, int], ...]:
    """The most frequent tokens, highest first."""
    return tuple(Counter(tokens).most_common(top))


def ngrams(tokens: Sequence[str], size: int, *, top: int = 10) -> tuple[tuple[str, int], ...]:
    """The most frequent word sequences of a given length."""
    if size < MIN_PHRASE_TOKENS:
        raise ValueError("an n-gram needs at least two tokens")
    phrases = Counter(
        " ".join(tokens[index : index + size]) for index in range(len(tokens) - size + 1)
    )
    return tuple(phrases.most_common(top))


def script_ratio(text: str) -> dict[str, float]:
    """The share of letters in the text that are Arabic, Latin, or neither."""
    arabic = len(_ARABIC_RANGE.findall(text))
    latin = len(_LATIN_RANGE.findall(text))
    total = arabic + latin
    if total == 0:
        return {"arabic": 0.0, "latin": 0.0}
    return {"arabic": arabic / total, "latin": latin / total}


def detect_language(text: str, *, threshold: float = 0.8) -> str:
    """The script the text is written in: arabic, latin, mixed or unknown."""
    ratio = script_ratio(text)
    if ratio["arabic"] == 0.0 and ratio["latin"] == 0.0:
        return "unknown"
    if ratio["arabic"] >= threshold:
        return "arabic"
    if ratio["latin"] >= threshold:
        return "latin"
    return "mixed"


@dataclass(frozen=True, slots=True)
class TextSummary:
    """What a document holds, as numbers."""

    characters: int
    tokens: int
    unique_tokens: int
    language: str
    top_terms: tuple[tuple[str, int], ...]
    top_phrases: tuple[tuple[str, int], ...]

    def to_dict(self) -> dict[str, Any]:
        """A JSON-ready view."""
        return {
            "characters": self.characters,
            "tokens": self.tokens,
            "unique_tokens": self.unique_tokens,
            "language": self.language,
            "top_terms": [{"term": term, "count": count} for term, count in self.top_terms],
            "top_phrases": [
                {"phrase": phrase, "count": count} for phrase, count in self.top_phrases
            ],
        }


def summarize(text: str, *, top: int = 10, phrase_size: int = 2) -> TextSummary:
    """Token counts, language and the most frequent terms and phrases."""
    tokens = tokenize(text, drop_stopwords=True)
    return TextSummary(
        characters=len(text),
        tokens=len(tokenize(text)),
        unique_tokens=len(set(tokens)),
        language=detect_language(text),
        top_terms=word_frequencies(tokens, top=top),
        top_phrases=ngrams(tokens, phrase_size, top=top) if len(tokens) >= phrase_size else (),
    )
