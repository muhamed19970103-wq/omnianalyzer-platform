"""Tests for exact and fuzzy duplicate detection."""

from __future__ import annotations

import pytest

from omni.analysis.dedup import (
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
        score = jaro_winkler("محمد حسنين", "محمد شديد")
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
