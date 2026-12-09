"""Tests for record linkage and its explanations."""

from __future__ import annotations

import pytest

from omni.analysis.linkage import (
    FieldRule,
    blocking_key,
    compare_field,
    compare_pair,
    evaluate,
    link,
)

RULES = (
    FieldRule("name", "jaro_winkler", 2.0),
    FieldRule("postcode", "exact", 1.0),
    FieldRule("born", "date", 1.0),
)

LEFT = [
    {"id": "a1", "name": "محمد حسنين", "postcode": "12345", "born": "1990-05-04"},
    {"id": "a2", "name": "سعيد كامل", "postcode": "99999", "born": "1985-01-01"},
]
RIGHT = [
    {"id": "b1", "name": "محمد شديد", "postcode": "12345", "born": "1990-05-04"},
    {"id": "b2", "name": "منى حسن", "postcode": "11111", "born": "2000-12-12"},
]


class TestFieldComparison:
    """Each comparison type scores what it says it scores."""

    def test_an_exact_field_scores_one_when_folded_equal(self) -> None:
        """Arabic folding is applied before an exact comparison."""
        score = compare_field(FieldRule("name", "exact"), {"name": "أحمد"}, {"name": "احمد"})
        assert score.score == 1.0
        assert "folding" in score.reason

    def test_a_missing_value_does_not_vote(self) -> None:
        """A blank field is excluded from the weighted score, not scored zero."""
        score = compare_field(FieldRule("name", "exact"), {"name": ""}, {"name": "أحمد"})
        assert not score.comparable
        assert "missing" in score.reason

    def test_a_date_field_compares_calendar_dates(self) -> None:
        """Two spellings of one date agree; different dates do not."""
        rule = FieldRule("born", "date")
        assert compare_field(rule, {"born": "1990-05-04"}, {"born": "4 مايو 1990"}).score == 1.0
        assert compare_field(rule, {"born": "1990-05-04"}, {"born": "1991-05-04"}).score == 0.0

    def test_a_numeric_field_uses_its_tolerance(self) -> None:
        """A numeric gap inside the tolerance still scores."""
        rule = FieldRule("amount", "numeric", tolerance=5)
        assert compare_field(rule, {"amount": "100"}, {"amount": "104"}).score == pytest.approx(0.6)


class TestPairScore:
    """The pair score is the weighted mean of the fields that could vote."""

    def test_a_pair_that_agrees_everywhere_scores_one(self) -> None:
        """Agreement on every comparable field is a full score."""
        pair = compare_pair(LEFT[0], RIGHT[0], RULES)
        assert pair.score > 0.95
        assert "agrees on name" in pair.explain()

    def test_a_missing_field_does_not_dilute_the_score(self) -> None:
        """A blank field leaves the denominator instead of counting against the pair."""
        left = {"id": "x", "name": "محمد حسنين", "postcode": "12345", "born": ""}
        pair = compare_pair(left, RIGHT[0], RULES)
        assert pair.score > 0.95
        assert "missing on born" in pair.explain()

    def test_a_disagreement_is_named_in_the_explanation(self) -> None:
        """A differing field appears in the written explanation."""
        left = {"id": "x", "name": "محمد حسنين", "postcode": "00000", "born": "1990-05-04"}
        pair = compare_pair(left, RIGHT[0], RULES)
        assert pair.score < 1.0
        assert "differs on postcode" in pair.explain()

    def test_every_field_carries_its_own_numbers(self) -> None:
        """The dict form lists each field with its score, weight and contribution."""
        payload = compare_pair(LEFT[0], RIGHT[0], RULES).to_dict()
        assert {field["name"] for field in payload["fields"]} == {"name", "postcode", "born"}
        assert all("contribution" in field for field in payload["fields"])


class TestBlocking:
    """Blocking is required and it cuts the candidate pairs."""

    def test_blocking_is_mandatory(self) -> None:
        """Linking without a blocking key is refused."""
        with pytest.raises(ValueError, match="blocking"):
            link(LEFT, RIGHT, RULES, block_on=[])

    def test_a_blocking_key_uses_folded_prefixes(self) -> None:
        """The key folds first, so hamza variants share a bucket."""
        assert blocking_key({"name": "أحمد"}, ["name"], length=3) == blocking_key(
            {"name": "احمد"}, ["name"], length=3
        )

    def test_blocking_compares_far_fewer_pairs_than_the_full_product(self) -> None:
        """A blocked run touches fewer pairs than left times right."""
        report = link(LEFT, RIGHT, RULES, block_on=["name"], threshold=0.5, block_length=3)
        assert report.candidate_pairs < len(LEFT) * len(RIGHT)
        assert report.blocks == len({blocking_key(record, ["name"], length=3) for record in RIGHT})

    def test_a_known_pair_is_linked_above_the_threshold(self) -> None:
        """The true pair is found, and its ids are the ones given."""
        report = link(LEFT, RIGHT, RULES, block_on=["name"], threshold=0.5, block_length=3)
        assert [(match.left_id, match.right_id) for match in report.matches] == [("a1", "b1")]
        assert report.matches[0].blocking_key


class TestEvaluation:
    """Precision and recall are computed against a truth set."""

    def test_precision_and_recall_on_a_hand_example(self) -> None:
        """Two of three predicted pairs are right; two of four truth pairs found."""
        scores = evaluate(
            [("a", "b"), ("c", "d"), ("e", "f")], [("a", "b"), ("c", "d"), ("g", "h"), ("i", "j")]
        )
        assert scores["true_positives"] == 2
        assert scores["precision"] == pytest.approx(0.6667)
        assert scores["recall"] == pytest.approx(0.5)
        assert scores["f1"] == pytest.approx(0.5714)

    def test_an_empty_prediction_has_zero_precision_and_recall(self) -> None:
        """No prediction is zero, not an error."""
        scores = evaluate([], [("a", "b")])
        assert scores["precision"] == 0.0
        assert scores["recall"] == 0.0
