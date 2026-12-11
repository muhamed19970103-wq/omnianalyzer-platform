"""Tests for exact and fuzzy duplicate detection."""

from __future__ import annotations

import pytest

from omni.analysis.dedup import (
    MAX_COMPARISONS,
    TooManyComparisonsError,
    backend,
    clusters,
    exact_groups,
    find_duplicates,
    fuzzy_matches,
    jaro_winkler,
    similarity,
)


class TestSimilarity:
    """The two similarity functions agree with their definitions."""

    def test_identical_strings_score_one(self) -> None:
        """A string is identical to itself."""
        assert jaro_winkler("محمد", "محمد") == 1.0
        assert similarity("INV-1", "INV-1") == 1.0

    def test_nothing_in_common_scores_zero(self) -> None:
        """Two strings with no shared character score zero."""
        assert jaro_winkler("abc", "xyz") == 0.0
        assert similarity("abc", "xyz") == 0.0

    def test_an_arabic_letter_swap_lowers_the_score_but_keeps_it_high(self) -> None:
        """One changed Arabic letter stays near the top of the scale."""
        score = jaro_winkler("محمد حسنين", "محمد حسين")
        assert 0.9 < score < 1.0

    def test_similarity_counts_characters_not_bytes(self) -> None:
        """Arabic text is measured per character, so one edit costs one unit."""
        assert similarity("فاتورة", "فاتوره") == pytest.approx(1 - 1 / 6)

    def test_the_backend_is_named(self) -> None:
        """The module says which engine computed the score."""
        assert backend() in {"rust", "python"}


class TestExactGroups:
    """Exact grouping is Arabic-aware."""

    def test_hamza_and_diacritics_land_in_one_group(self) -> None:
        """«أحمد» and «احمد» and «أحمــد» are one group."""
        groups = exact_groups(["أحمد", "احمد", "أحمــد", "سعيد"])
        assert groups == ((0, 1, 2),)

    def test_a_column_without_duplicates_has_no_groups(self) -> None:
        """Nothing is invented when every value is unique."""
        assert exact_groups(["a", "b", "c"]) == ()


class TestFuzzyMatches:
    """Fuzzy matching reports scores and reasons, above a threshold."""

    def test_a_near_duplicate_is_reported_with_its_reason(self) -> None:
        """A one-letter difference is reported and explained."""
        matches = fuzzy_matches(["شركة النيل", "شركه النيل", "مصرف القاهرة"], threshold=0.9)
        assert len(matches) == 1
        assert matches[0].folded_equal
        assert any("folding" in reason for reason in matches[0].reasons)

    def test_the_threshold_is_respected(self) -> None:
        """Raising the threshold above the pair's score removes it."""
        assert fuzzy_matches(["INVOICE-2026", "INVOICE-2027"], threshold=0.99) == ()
        assert fuzzy_matches(["INVOICE-2026", "INVOICE-2027"], threshold=0.8)

    def test_a_bad_threshold_is_refused(self) -> None:
        """A threshold outside (0, 1] is a named error."""
        with pytest.raises(ValueError, match="threshold"):
            fuzzy_matches(["a"], threshold=0)

    def test_the_python_backend_gives_the_same_matches(self) -> None:
        """The fallback path finds the same pairs as the compiled one."""
        values = ["احمد علي", "احمد على", "محمد سعيد", "INV-1", "INV-1"]
        compiled = fuzzy_matches(values, threshold=0.85)
        fallback = fuzzy_matches(values, threshold=0.85, use_rust_pairs=False)
        assert [(m.left, m.right) for m in compiled] == [(m.left, m.right) for m in fallback]
        assert [round(m.score, 9) for m in compiled] == [round(m.score, 9) for m in fallback]


class TestClusters:
    """Clusters merge transitive matches into one group."""

    def test_a_chain_becomes_one_cluster(self) -> None:
        """Three values joined pairwise end up in a single cluster."""
        values = ["abc", "abd", "abe"]
        matches = fuzzy_matches(values, threshold=0.6)
        assert clusters(len(values), matches) == ((0, 1, 2),)

    def test_a_report_carries_groups_matches_and_clusters(self) -> None:
        """One call gives the whole picture, with the backend named."""
        report = find_duplicates(["شركة النيل", "شركه النيل", "شركة النور"], threshold=0.95)
        payload = report.to_dict()
        assert payload["exact_groups"] == [[0, 1]]
        assert payload["exact_pairs"] == 1
        assert payload["clusters"] == [[0, 1]]
        assert payload["backend"] in {"rust", "python"}

    def test_a_lower_threshold_pulls_a_similar_name_into_the_cluster(self) -> None:
        """«شركة النيل» and «شركة النور» score 0.92, so a 0.90 threshold merges them."""
        report = find_duplicates(["شركة النيل", "شركه النيل", "شركة النور"], threshold=0.9)
        assert report.clusters == ((0, 1, 2),)
        assert any(not match.folded_equal for match in report.matches)


class TestWorkIsBounded:
    """A column too large to compare pairwise is refused, not left to hang.

    The pure-Python path scores every pair. Measured on this machine it takes 0.63 s
    for 500 values, 2.50 s for 1,000 and 10.14 s for 2,000, which is quadratic: a
    200,000-line vendor file would be 20 billion pairs and hours of a frozen window.
    """

    def _values(self, count: int) -> list[str]:
        return [f"مورد رقم {index:06d}" for index in range(count)]

    def test_a_column_above_the_cap_is_refused_with_its_size(self) -> None:
        """4,000 values are 7,998,000 pairs, above the five million cap."""
        with pytest.raises(TooManyComparisonsError) as caught:
            fuzzy_matches(self._values(4000), threshold=0.9, use_rust_pairs=False)
        message = str(caught.value)
        assert "7998000" in message
        assert "block_prefix" in message

    def test_the_cap_is_what_the_module_declares(self) -> None:
        """The refusal is the declared number, not a hidden one."""
        with pytest.raises(TooManyComparisonsError, match=str(MAX_COMPARISONS)):
            fuzzy_matches(self._values(4000), use_rust_pairs=False)

    def test_a_blocking_prefix_makes_a_large_column_finish(self) -> None:
        """Blocking compares only values that share their opening characters."""
        alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
        values = [
            f"{alphabet[index % 26]}{alphabet[(index // 26) % 26]} مورد {index:06d}"
            for index in range(4000)
        ]
        matches = fuzzy_matches(values, threshold=0.99, use_rust_pairs=False, block_prefix=2)
        assert isinstance(matches, tuple)
        with pytest.raises(TooManyComparisonsError):
            fuzzy_matches(values, threshold=0.99, use_rust_pairs=False)

    def test_blocking_drops_a_pair_that_differs_at_the_first_character(self) -> None:
        """The recall the blocking gives up is written down, not discovered later."""
        values = ["شركة النيل", "بكة النيل"]
        assert fuzzy_matches(values, threshold=0.85, use_rust_pairs=False)
        assert fuzzy_matches(values, threshold=0.85, use_rust_pairs=False, block_prefix=1) == ()

    def test_the_report_records_how_many_pairs_were_compared(self) -> None:
        """A reviewer can see the work behind the matches."""
        report = find_duplicates(["شركة النيل", "شركه النيل", "مصرف القاهرة"], use_rust_pairs=False)
        assert report.comparisons == 3
        assert report.block_prefix is None
        assert report.to_dict()["comparisons"] == 3

    def test_the_blocked_report_counts_the_blocked_pairs(self) -> None:
        """With blocking, the count is the pairs inside the buckets."""
        report = find_duplicates(
            ["شركة النيل", "شركه النيل", "مصرف القاهرة"],
            use_rust_pairs=False,
            block_prefix=1,
        )
        assert report.block_prefix == 1
        assert report.comparisons == 1

    def test_a_prefix_below_one_character_is_refused(self) -> None:
        """A prefix of zero is no blocking at all, and would pass the cap unchecked."""
        with pytest.raises(ValueError, match="at least one character"):
            fuzzy_matches(["a", "b"], block_prefix=0, use_rust_pairs=False)
