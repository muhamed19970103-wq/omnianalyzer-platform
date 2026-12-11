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

Three more rules keep one entity on one key when the two systems typed it
differently. A Latin accent is dropped, so ``Café`` and ``Cafe`` are one word. A
dotted abbreviation is joined before the text is split, so ``S.A.E.``, ``S.A.E``
and ``SAE`` are one legal form and punctuation cannot change a key. And an Arabic
name particle keeps the word after it, so «عبد الله» and «عبدالله» are one token,
while «عبد الله» and «عبد الرحمن» stay two different names.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Final

from omni.analysis.dedup import jaro_winkler
from omni.values.text import arabic_match_key, fold_digits

#: Words that describe what a business is, not which business it is.
#: The Arabic entries are written the way the fold leaves them (ta-marbuta becomes
#: ha), and an abbreviated form is written the way the dot-join leaves it, so
#: «ش.م.م» arrives here as «شمم». «al» and «el» are the Arabic article as a
#: transliteration prints it: dropping it is what lets «Al Noor Trading» meet
#: «النور للتجارة» on the part that names the business.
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
        "شركاه",
        "وشركاه",
        "توصيه",
        "تضامن",
        "مساهمه",
        "شمم",
        "شذمم",
        "ذمم",
        "مم",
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
        "ag",
        "bv",
        "nv",
        "sarl",
        "sas",
        "sae",
        "kft",
        "est",
        "establishment",
        "the",
        "and",
        "for",
        "of",
        "al",
        "el",
    }
)

#: Arabic prefixes a token may carry: the article, and the article behind a
#: conjunction, a preposition or a preposition with «ف». Longest first.
_ARABIC_PREFIXES: Final[tuple[str, ...]] = ("وال", "بال", "كال", "فال", "لل", "ال")

#: Words that name a kind of street rather than a place.
_ADDRESS_FILLER: Final[frozenset[str]] = frozenset(
    {
        "شارع",
        "street",
        "st",
        "road",
        "rd",
        "طريق",
        "ميدان",
        "square",
        "sq",
        "building",
        "عماره",
        "برج",
        "tower",
    }
)

_NON_WORD: Final[re.Pattern[str]] = re.compile(r"[^\w\s]|_", re.UNICODE)
#: Punctuation that separates two words a person reads as two words. A dash between
#: two halves of a name is a space, not glue: ``Al-Noor`` is ``Al Noor``, and the
#: article has to leave both of them or the two spellings never meet.
_WORD_BREAKS: Final[re.Pattern[str]] = re.compile(r"[\-\u2010\u2011\u2012\u2013\u2014\u2015_/]")
_EDGE_PUNCT: Final[re.Pattern[str]] = re.compile(r"^[\W_]+|[\W_]+$", re.UNICODE)

#: Arabic name particles: they belong to the word after them, not to the one before.
_NAME_PARTICLES: Final[frozenset[str]] = frozenset({"عبد", "ابو", "ام", "ابن", "بن", "بنت"})

#: How a particle is written before it is joined: «بن» and «ابن» are one word.
_PARTICLE_ALIASES: Final[dict[str, str]] = {"بن": "ابن"}

#: A dotted abbreviation needs at least this many parts to be one.
_MIN_DOTTED_PARTS: Final[int] = 2
#: The longest part of a dotted abbreviation that is still one abbreviation.
_MAX_ABBREVIATION_PART: Final[int] = 2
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


def _join_dotted(token: str) -> str:
    """Join a dotted abbreviation, so ``S.A.E.`` and «ش.م.م» are single words.

    Only dots between short alphabetic parts are joined: a decimal point and a
    sentence's full stop keep their meaning, because neither sits between two one-
    or two-letter parts.
    """
    core = _EDGE_PUNCT.sub("", token)
    if "." not in core:
        return core
    parts = core.split(".")
    if len(parts) < _MIN_DOTTED_PARTS or not all(
        part.isalpha() and len(part) <= _MAX_ABBREVIATION_PART for part in parts
    ):
        return core
    return "".join(parts)


def _fold_words(value: str) -> list[str]:
    """Fold a value and split it into lowercase words with no punctuation.

    An ampersand is read as the word it stands for, so «&» and «and» fold the same
    way; a Latin accent is dropped, so ``Café`` and ``Cafe`` are one word; a dash
    is read as the space a person reads it as, so ``Al-Noor`` and ``Al Noor`` fold
    the same way and the article is dropped from both; and a dotted abbreviation is
    joined before the split, so the way a suffix was punctuated cannot change the
    key it produces.
    """
    prepared = _WORD_BREAKS.sub(" ", value.replace("&", " and "))
    decomposed = unicodedata.normalize("NFKD", prepared)
    without_accents = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    words: list[str] = []
    for raw in arabic_match_key(without_accents).split():
        word = _NON_WORD.sub("", _join_dotted(raw))
        if word:
            words.append(word)
    return words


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


def _add_token(tokens: list[str], token: str, drop: frozenset[str]) -> None:
    """Keep a token once, unless it names no identity or is too short to."""
    if token in drop or len(token) < _MIN_TOKEN_LEN:
        return
    if token not in tokens:
        tokens.append(token)


def _identity_tokens(value: str, drop: frozenset[str]) -> list[str]:
    """The identity-bearing tokens of a value, with an Arabic particle kept whole.

    A particle is joined to the word after it before the article is stripped, so
    «عبد الله» and «عبدالله» reach the same token: joining first is what makes the
    two spellings one name, and stripping first would leave «له» on one side and
    «عبدالله» on the other.
    """
    tokens: list[str] = []
    particle = ""
    for word in _fold_words(value):
        if word in _NAME_PARTICLES:
            if particle:
                _add_token(tokens, particle, drop)
            particle = _PARTICLE_ALIASES.get(word, word)
            continue
        joined = f"{particle}{word}" if particle else word
        particle = ""
        _add_token(tokens, _strip_affixes(joined), drop)
    if particle:
        _add_token(tokens, particle, drop)
    return tokens


def name_tokens(value: str) -> tuple[str, ...]:
    """The identity-bearing tokens of a name, in the order they were written.

    «شركة النور للتجارة ش.م.م» becomes ``("نور", "تجاره")``: the legal form is gone
    with its abbreviation, the article is gone, and what is left is what
    distinguishes this business from the other business in the same street. A
    particle keeps the word after it, so «عبد الله» and «عبدالله» are one token.
    """
    return tuple(_identity_tokens(value, _LEGAL_FORMS))


def name_key(value: str) -> str:
    """One string a name can be compared on, tokens in their original order."""
    return " ".join(name_tokens(value))


def address_tokens(value: str) -> tuple[str, ...]:
    """The tokens of an address: numbers kept, street words dropped."""
    return tuple(_identity_tokens(value, _ADDRESS_FILLER))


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
