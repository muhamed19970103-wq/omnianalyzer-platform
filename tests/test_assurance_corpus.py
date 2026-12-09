"""The seeded fraud corpus: declared, reproducible, and measured per type."""

from __future__ import annotations

from decimal import Decimal

from omni.assurance.corpus import DEFAULT_RATES, build_ledger, detection
from omni.assurance.reproduce import canonical, result_hash, run_twice


class TestCorpus:
    """The corpus declares itself generated and plants the declared share."""

    def test_the_spec_declares_generation_and_seed(self) -> None:
        """A reader can see the data is generated and which seed built it."""
        spec = build_ledger().spec()
        assert spec["generated"] is True
        assert spec["seed"] == 20260302
        assert spec["rates"] == DEFAULT_RATES

    def test_the_planted_counts_follow_the_rates(self) -> None:
        """Each type is planted at its declared share of six hundred entries."""
        spec = build_ledger().spec()
        planted = spec["planted"]
        assert planted["unbalanced"] == 18
        assert planted["round_amount"] == 30
        assert planted["weekend_posting"] == 12
        assert planted["backdated"] == 12
        assert planted["related_party"] == 1

    def test_every_planted_type_is_detected_with_no_false_positives(self) -> None:
        """The measured detection rate is one and nothing clean is flagged."""
        rows = detection(build_ledger())["rows"]
        for row in rows:
            assert row["planted"] > 0
            assert row["detected"] == row["planted"], row
            assert row["detection_rate"] == 1.0, row
            assert row["false_positives"] == 0, row

    def test_a_different_seed_gives_a_different_ledger(self) -> None:
        """The seed really drives the draw."""
        first = result_hash(
            build_ledger(seed=1).spec() | {"entries": len(build_ledger(seed=1).entries)}
        )
        second = result_hash(
            build_ledger(seed=2).spec() | {"entries": len(build_ledger(seed=2).entries)}
        )
        assert first != second


class TestReproducibility:
    """Two runs of the same work give the same hash."""

    def test_two_runs_of_the_detection_are_identical(self) -> None:
        """Building the corpus twice produces one hash."""
        first = result_hash(detection(build_ledger()))
        second = result_hash(detection(build_ledger()))
        assert first == second

    def test_run_twice_reports_identical(self) -> None:
        """The helper returns both hashes and the comparison."""
        outcome = run_twice(lambda: detection(build_ledger()))
        assert outcome["identical"] is True
        assert outcome["first"] == outcome["second"]

    def test_decimals_are_canonical_as_strings(self) -> None:
        """A Decimal and its text are the same canonical value, never a float."""
        assert canonical({"amount": Decimal("0.30")}) == '{"amount":"0.30"}'
        assert canonical({"amount": Decimal("0.3")}) == '{"amount":"0.3"}'

    def test_sets_are_ordered_in_the_canonical_form(self) -> None:
        """A set has one canonical order, so its hash does not depend on insertion."""
        assert canonical({"a": {3, 1, 2}}) == canonical({"a": {1, 2, 3}})

    def test_key_order_does_not_change_the_hash(self) -> None:
        """Sorted keys mean the same numbers give the same hash."""
        assert result_hash({"b": 1, "a": 2}) == result_hash({"a": 2, "b": 1})
