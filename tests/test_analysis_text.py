"""Arabic and English text analytics."""

from __future__ import annotations

import pytest

from omni.analysis.text import (
    detect_language,
    ngrams,
    script_ratio,
    summarize,
    tokenize,
    word_frequencies,
)


class TestTokenize:
    """Tokens are folded, so Arabic spelling variants count once."""

    def test_arabic_variants_become_one_token(self) -> None:
        """«أحمد» and «احمد» produce the same token."""
        assert tokenize("أحمد") == tokenize("احمد") == ["احمد"]

    def test_diacritics_and_tatweel_are_removed(self) -> None:
        """A voweled word and a stretched word give the plain token."""
        assert tokenize("مُحَمَّد") == ["محمد"]
        assert tokenize("محمـــد") == ["محمد"]

    def test_arabic_indic_digits_are_tokens(self) -> None:
        """Digits are kept and folded to Latin ones."""
        assert tokenize("فاتورة ١٢٣") == ["فاتوره", "123"]

    def test_stopwords_are_dropped_only_on_request(self) -> None:
        """Stopword removal is explicit, so a caller can keep the raw tokens."""
        assert tokenize("الفاتورة في المكتب") == ["الفاتوره", "في", "المكتب"]
        assert tokenize("الفاتورة في المكتب", drop_stopwords=True) == ["الفاتوره", "المكتب"]


class TestFrequencies:
    """Counting and phrase extraction."""

    def test_frequencies_are_ordered_by_count(self) -> None:
        """The most frequent term comes first."""
        tokens = tokenize("فاتورة فاتورة إيصال")
        assert word_frequencies(tokens) == (("فاتوره", 2), ("ايصال", 1))

    def test_phrases_are_counted_as_word_sequences(self) -> None:
        """A repeated bigram is counted."""
        tokens = tokenize("ضريبة قيمة مضافة ضريبة قيمة")
        assert ngrams(tokens, 2)[0] == ("ضريبه قيمه", 2)

    def test_a_one_word_phrase_is_refused(self) -> None:
        """A phrase needs two tokens."""
        with pytest.raises(ValueError, match="two tokens"):
            ngrams(["a"], 1)


class TestLanguage:
    """Language detection reports the script, and says so."""

    def test_arabic_text_is_arabic(self) -> None:
        """Arabic letters make the text Arabic."""
        assert detect_language("هذه فاتورة ضريبية") == "arabic"

    def test_english_text_is_latin(self) -> None:
        """Latin letters make the text Latin."""
        assert detect_language("this is a tax invoice") == "latin"

    def test_mixed_text_is_mixed(self) -> None:
        """Neither script dominates, so the answer is mixed."""
        assert detect_language("فاتورة INV-2026") == "mixed"

    def test_text_without_letters_is_unknown(self) -> None:
        """Digits alone carry no script."""
        assert detect_language("12345") == "unknown"
        assert script_ratio("12345") == {"arabic": 0.0, "latin": 0.0}

    def test_eastern_arabic_digits_are_not_arabic_letters(self) -> None:
        """A cell of Arabic-Indic numbers is numbers, not Arabic prose.

        The Arabic block holds the digits as well as the letters, so ١٢٣٤٥ counted
        as five Arabic letters and a numeric column came back as "arabic".
        """
        assert detect_language("١٢٣٤٥") == "unknown"
        assert script_ratio("١٢٣٤٥") == {"arabic": 0.0, "latin": 0.0}
        assert script_ratio("فاتورة ١٢٣") == {"arabic": 1.0, "latin": 0.0}

    def test_the_ratio_adds_up(self) -> None:
        """The two shares sum to one when there are letters."""
        ratio = script_ratio("فاتورة invoice")
        assert ratio["arabic"] + ratio["latin"] == pytest.approx(1.0)


class TestSummary:
    """The document summary carries counts, language and top terms."""

    def test_the_summary_counts_and_ranks(self) -> None:
        """Tokens, unique tokens, language and top terms are all reported."""
        summary = summarize("ضريبة القيمة المضافة على الفاتورة، ضريبة القيمة.")
        payload = summary.to_dict()
        assert payload["language"] == "arabic"
        assert payload["tokens"] > payload["unique_tokens"] > 0
        assert payload["top_terms"][0]["term"] == "ضريبه"
        assert payload["top_phrases"][0]["phrase"] == "ضريبه القيمه"
