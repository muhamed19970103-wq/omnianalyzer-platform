"""Sampling: published reliability factors, Clopper-Pearson, and reproducibility."""

from __future__ import annotations

from pathlib import Path

import pytest
from statsmodels.stats.proportion import proportion_confint

from omni.assurance.sampling import (
    Sample,
    attribute_upper_limit,
    mus_sample,
    mus_upper_limit,
    poisson_cdf,
    random_sample,
    reliability_factor,
    stratified_sample,
)


class TestReliabilityFactors:
    """The factors match the published MUS table values."""

    def test_ninety_five_percent_factors(self) -> None:
        """3.00, 4.75 and 6.30 at 95% confidence, as the tables print them."""
        assert reliability_factor(0, 0.95) == pytest.approx(3.00, abs=0.005)
        assert reliability_factor(1, 0.95) == pytest.approx(4.75, abs=0.01)
        assert reliability_factor(2, 0.95) == pytest.approx(6.30, abs=0.01)

    def test_ninety_percent_zero_error_factor(self) -> None:
        """2.31 at 90% confidence: the table prints 2.31 where -ln(0.10) is 2.3026."""
        assert reliability_factor(0, 0.90) == pytest.approx(2.31, abs=0.01)

    def test_the_rest_of_the_ninety_percent_column(self) -> None:
        """The downloaded AICPA table prints 3.89 for one error and 5.33 for two at 90%."""
        # The table rounds up to two decimals, so the comparison allows one hundredth.
        assert reliability_factor(1, 0.90) == pytest.approx(3.89, abs=0.01)
        assert reliability_factor(2, 0.90) == pytest.approx(5.33, abs=0.01)

    def test_the_table_file_is_kept_with_the_source(self) -> None:
        """The published table the tests compare against is stored in the repository."""
        table = Path(__file__).resolve().parents[1] / "docs/sources/aicpa-mus-appendix-c.txt"
        assert table.is_file()
        text = table.read_text(encoding="utf-8")
        for printed in ("3.00", "4.75", "6.30", "2.31"):
            assert printed in text

    def test_factors_rise_with_errors(self) -> None:
        """More errors cannot lower the factor."""
        factors = [reliability_factor(errors, 0.95) for errors in range(5)]
        assert factors == sorted(factors)

    def test_bad_inputs_are_refused(self) -> None:
        """A negative count or an impossible confidence is an error."""
        with pytest.raises(ValueError, match="cannot be negative"):
            reliability_factor(-1)
        with pytest.raises(ValueError, match="between zero and one"):
            reliability_factor(0, 1.5)

    def test_the_poisson_cdf_sums_to_one(self) -> None:
        """The distribution used to solve the factors is a distribution."""
        assert poisson_cdf(60, 3.0) == pytest.approx(1.0)


class TestMusBound:
    """The Stringer bound behaves as the method defines."""

    def test_no_errors_gives_interval_times_the_zero_factor(self) -> None:
        """An interval of 1,000 with no errors gives 2,995.73 at 95%."""
        result = mus_upper_limit([], 1000)
        assert result["upper_limit"] == pytest.approx(2995.73, abs=0.01)
        assert result["factor"] == pytest.approx(3.00, abs=0.005)

    def test_a_full_taint_gives_the_one_error_factor(self) -> None:
        """One 100% taint with an interval of 1,000 gives 4,743.9."""
        result = mus_upper_limit([1.0], 1000)
        assert result["upper_limit"] == pytest.approx(4743.9, abs=0.5)

    def test_taints_are_sorted_before_use(self) -> None:
        """Order of the taints does not change the bound."""
        assert mus_upper_limit([0.2, 0.9], 500) == mus_upper_limit([0.9, 0.2], 500)


class TestClopperPearson:
    """The attribute upper limit is the Clopper-Pearson one-sided bound."""

    def test_no_errors_in_sixty(self) -> None:
        """1 - 0.05^(1/60), which is the exact bound."""
        assert attribute_upper_limit(0, 60) == pytest.approx(1 - 0.05 ** (1 / 60), abs=1e-6)

    def test_it_matches_statsmodels_one_sided(self) -> None:
        """Statsmodels' beta-interval upper bound at alpha 0.10 is the same number."""
        expected = proportion_confint(3, 100, alpha=0.10, method="beta")[1]
        assert attribute_upper_limit(3, 100) == pytest.approx(expected, abs=1e-6)

    def test_every_item_in_error_is_certain(self) -> None:
        """A sample where everything failed has an upper limit of one."""
        assert attribute_upper_limit(5, 5) == 1.0

    def test_bad_inputs_are_refused(self) -> None:
        """Errors above the sample size are impossible."""
        with pytest.raises(ValueError, match="between zero and the sample size"):
            attribute_upper_limit(6, 5)
        with pytest.raises(ValueError, match="at least one"):
            attribute_upper_limit(0, 0)


class TestDrawing:
    """Samples are reproducible from the recorded seed."""

    def test_the_same_seed_gives_the_same_sample(self) -> None:
        """Two draws with one seed have one fingerprint."""
        first = random_sample(10, 100, seed=42)
        second = random_sample(10, 100, seed=42)
        assert first.indexes == second.indexes
        assert first.fingerprint() == second.fingerprint()

    def test_a_different_seed_gives_a_different_sample(self) -> None:
        """A different seed is a different sample."""
        assert random_sample(10, 100, seed=42).indexes != random_sample(10, 100, seed=43).indexes

    def test_the_size_bounds_are_checked(self) -> None:
        """A sample larger than the population is refused."""
        with pytest.raises(ValueError, match="between zero and the population"):
            random_sample(101, 100, seed=1)

    def test_mus_favours_large_items(self) -> None:
        """Probability proportional to size: the biggest item appears most often."""
        amounts = [1, 1, 1, 97]
        hits = sum(1 for seed in range(100) if 3 in mus_sample(amounts, 2, seed=seed).indexes)
        assert hits >= 90

    def test_mus_needs_value_in_the_population(self) -> None:
        """A population of zeros has no monetary units to sample."""
        with pytest.raises(ValueError, match="no monetary value"):
            mus_sample([0, 0], 2, seed=1)

    def test_strata_get_their_own_samples(self) -> None:
        """One sample per stratum, each with its requested size."""
        result = stratified_sample(
            {"كبيرة": [1, 2, 3], "صغيرة": [4, 5]}, {"كبيرة": 2, "صغيرة": 1}, seed=5
        )
        assert set(result) == {"كبيرة", "صغيرة"}
        assert result["كبيرة"].size == 2
        assert result["صغيرة"].size == 1

    def test_the_fingerprint_is_stable(self) -> None:
        """The same sample object always hashes the same."""
        sample = Sample(method="random", size=2, seed=1, indexes=(1, 2))
        assert sample.fingerprint() == sample.fingerprint()
