"""Comparison keys for Arabic and Latin entity names and identifiers.

Every key here is derived on demand and never written back: the value the user
sees stays the value the source had. The Arabic work itself is the project's own
primitive - :func:`omni.values.text.arabic_match_key` folds the alef forms,
ta-marbuta, alef-maqsura, tashkeel, tatweel and Arabic-Indic digits - and this
module adds the two things entity matching needs on top of it.

The first is the vocabulary that carries no identity: «شركة», «مؤسسة», "Ltd",
"LLC". Dropping it makes «شركة النور للتجارة» and «النور للتجارة» one name
instead of two similar ones.

The second is the Arabic affix: «للتجارة», «والتجارة» and «تجارة» are the same
word to a reader and three words to a tokenizer, so the article and the prefixed
conjunctions are stripped before a token becomes a key.
"""

from __future__ import annotations

import re
from typing import Final

from omni.analysis.dedup import jaro_winkler
from omni.values.text import arabic_match_key, fold_digits

#: Words that describe what a business is, not which business it is.
_LEGAL_FORMS: Final[frozenset[str]] = frozenset(
    {
        "شركه",
        "شركات",
        "مؤسسه",
        "مؤسسات",
        "مصنع",
        "معرض",
        "مكتب",
        "محل",
        "متجر",
        "company",
        "companies",
        "co",
        "ltd",
        "limited",
        "llc",
        "llp",
        "inc",
        "incorporated",
        "corp",
        "corporation",
        "plc",
        "gmbh",
        "est",
        "establishment",
        "the",
        "and",
        "for",
        "of",
    }
)

#: Arabic prefixes a token may carry: the article, and the article behind a
#: conjunction, a preposition or a preposition with «ف». Longest first.
_ARABIC_PREFIXES: Final[tuple[str, ...]] = ("وال", "بال", "كال", "فال", "لل", "ال")

#: Words that name a kind of street rather than a place.
_ADDRESS_FILLER: Final[frozenset[str]] = frozenset(
    {"شارع", "street", "st", "road", "rd", "طريق", "ميدان", "square", "sq"}
)

_NON_WORD: Final[re.Pattern[str]] = re.compile(r"[^\w\s]|_", re.UNICODE)
_DIGITS_ONLY_KINDS: Final[frozenset[str]] = frozenset(
    {"tax_id", "national_id", "commercial_registry", "account_no", "customer_no"}
)

#: A token shorter than this says nothing about a name.
_MIN_TOKEN_LEN: Final[int] = 2
#: A prefix is only stripped when what remains is still a word.
_MIN_STEM_LEN: Final[int] = 3
#: Digits of a phone number that identify the subscriber locally.
_SUBSCRIBER_DIGITS: Final[int] = 9
#: Egypt's country code, dropped before a phone key is compared.
_COUNTRY_CODE: Final[str] = "20"
_MIN_INTERNATIONAL_LEN: Final[int] = 11


def _fold_words(value: str) -> list[str]:
    """Fold a value and split it into lowercase words with no punctuation."""
    return _NON_WORD.sub(" ", arabic_match_key(value)).split()


def _strip_affixes(token: str) -> str:
    """Remove the Arabic article and its prefixed conjunctions and prepositions."""
    changed = True
    while changed:
        changed = False
        for prefix in _ARABIC_PREFIXES:
            if token.startswith(prefix) and len(token) - len(prefix) >= _MIN_STEM_LEN:
                token = token[len(prefix) :]
                changed = True
                break
    return token


def name_tokens(value: str) -> tuple[str, ...]:
    """The identity-bearing tokens of a name, in the order they were written.

    «شركة النور للتجارة» becomes ``("نور", "تجاره")``: the legal form is gone, the
    article is gone, and what is left is what distinguishes this business from the
    other business in the same street.
    """
    tokens: list[str] = []
    for word in _fold_words(value):
        token = _strip_affixes(word)
        if token in _LEGAL_FORMS or len(token) < _MIN_TOKEN_LEN:
            continue
        if token not in tokens:
            tokens.append(token)
    return tuple(tokens)


def name_key(value: str) -> str:
    """One string a name can be compared on, tokens in their original order."""
    return " ".join(name_tokens(value))


def address_tokens(value: str) -> tuple[str, ...]:
    """The tokens of an address: numbers kept, street words dropped."""
    tokens: list[str] = []
    for word in _fold_words(value):
        token = _strip_affixes(word)
        if token in _ADDRESS_FILLER or len(token) < _MIN_TOKEN_LEN:
            continue
        if token not in tokens:
            tokens.append(token)
    return tuple(tokens)


def _jaccard(left: tuple[str, ...], right: tuple[str, ...]) -> float:
    """Overlap of two token sets, 0 when either is empty."""
    if not left or not right:
        return 0.0
    first, second = set(left), set(right)
    return len(first & second) / len(first | second)


def token_set_score(left: str, right: str) -> float:
    """How much of the two names' identity vocabulary the two share."""
    return _jaccard(name_tokens(left), name_tokens(right))


def address_score(left: str, right: str) -> float:
    """How much of the two addresses' vocabulary the two share."""
    return _jaccard(address_tokens(left), address_tokens(right))


#: How many characters of a name the character comparison looks at. Long enough for a
#: full legal name with its address, short enough that a damaged line cannot stall it.
_MAX_SCORE_CHARS: Final[int] = 512


def sequence_score(left: str, right: str) -> float:
    """Character similarity of the two folded names, for spelling differences.

    «النور للتجاره» and «النور للتجاره والاستيراد» share a prefix, so a character
    score stays high where a token score would fall; the two measures answer
    different questions and the comparison takes whichever is stronger.
    """
    left_key, right_key = name_key(left), name_key(right)
    if not left_key or not right_key:
        return 0.0
    # A name or an address is never this long. A damaged extractor can hand over a
    # 100k-character line, and the character comparison costs time quadratic in its
    # length, so the comparison is bounded to the part a reader would recognise.
    return jaro_winkler(left_key[:_MAX_SCORE_CHARS], right_key[:_MAX_SCORE_CHARS])


def phone_key(raw: str) -> str:
    """The subscriber part of a phone number, so ``+20`` and ``0`` do not split it.

    A number written ``+20 100 123 4567``, ``0100 123 4567`` or
    ``0020-100-123-4567`` is one line, and a match on the last nine digits finds
    it. A number shorter than that is compared as it stands.
    """
    digits = re.sub(r"\D", "", fold_digits(raw))
    if digits.startswith("00"):
        digits = digits[2:]
    if digits.startswith(_COUNTRY_CODE) and len(digits) >= _MIN_INTERNATIONAL_LEN:
        digits = digits[2:]
    digits = digits.lstrip("0")
    return digits[-_SUBSCRIBER_DIGITS:] if len(digits) > _SUBSCRIBER_DIGITS else digits


def email_key(raw: str) -> str:
    """An email address folded for comparison: lower case, no spaces."""
    return arabic_match_key(raw).replace(" ", "")


def identifier_key(kind: str, raw: str) -> str:
    """The comparison key of an identifier of ``kind``.

    Numbers keep their digits and lose their separators, because
    ``123-456-789`` and ``١٢٣٤٥٦٧٨٩`` are one tax number. An IBAN keeps its
    letters, upper-cased, because the check digits are part of the identity.
    """
    name = str(getattr(kind, "value", kind))
    if name == "iban":
        return re.sub(r"[^0-9a-z]", "", arabic_match_key(raw).replace(" ", "")).upper()
    if name in _DIGITS_ONLY_KINDS:
        return re.sub(r"\D", "", fold_digits(raw))
    return arabic_match_key(raw).replace(" ", "")
