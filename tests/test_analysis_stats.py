"""Statistics checked against scipy, on the same numbers.

scipy is a test-only dependency here: the product computes every p-value with the
regularised incomplete beta and gamma functions in `omni.analysis.stats`, and
these tests are what make that claim checkable.
"""

from __future__ import annotations

import numpy as np
import pytest
from scipy import stats as reference

from omni.analysis.stats import (
    anova_one_way,
    chi2_sf,
    chi_square_independence,
    describe,
    f_sf,
    kurtosis,
    mann_whitney,
    mean,
    normal_sf,
    quantile,
    skewness,
    stdev,
    t_sf,
    t_test_one_sample,
    t_test_paired,
    t_test_two_sample,
    variance,
)

SAMPLE = [12.0, 15.0, 11.0, 18.0, 22.0, 9.0, 14.0, 17.0, 13.0, 16.0, 21.0, 10.0]
OTHER = [8.0, 9.0, 12.0, 7.0, 11.0, 10.0, 6.0, 13.0, 9.0, 8.0, 12.0, 5.0]
THIRD = [20.0, 22.0, 19.0, 25.0, 21.0, 18.0, 24.0, 23.0, 20.0, 22.0, 26.0, 19.0]


class TestDistributionFunctions:
    """The distribution tails agree with scipy."""

    @pytest.mark.parametrize("value", [0.0, 0.5, 1.0, 1.96, 3.5])
    def test_the_normal_tail_matches_scipy(self, value: float) -> None:
        """The normal survival function matches scipy to twelve digits."""
        assert normal_sf(value) == pytest.approx(reference.norm.sf(value), rel=1e-12)

    @pytest.mark.parametrize(("value", "df"), [(0.5, 3), (1.96, 10), (4.0, 25), (-2.2, 7)])
    def test_the_t_tail_matches_scipy(self, value: float, df: int) -> None:
        """Student's t survival function matches scipy to twelve digits."""
        assert t_sf(value, df) == pytest.approx(reference.t.sf(value, df), rel=1e-12)

    @pytest.mark.parametrize(("value", "df"), [(0.5, 1), (3.84, 2), (12.0, 5), (30.0, 20)])
    def test_the_chi_square_tail_matches_scipy(self, value: float, df: int) -> None:
        """The chi-square survival function matches scipy to twelve digits."""
        assert chi2_sf(value, df) == pytest.approx(reference.chi2.sf(value, df), rel=1e-12)

    @pytest.mark.parametrize(("value", "df1", "df2"), [(0.5, 2, 10), (3.0, 3, 20), (1.2, 5, 5)])
    def test_the_f_tail_matches_scipy(self, value: float, df1: int, df2: int) -> None:
        """The F survival function matches scipy to twelve digits."""
        assert f_sf(value, df1, df2) == pytest.approx(reference.f.sf(value, df1, df2), rel=1e-12)


class TestDescriptives:
    """Descriptive statistics match scipy and numpy on the same sample."""

    def test_the_mean_matches_numpy(self) -> None:
        """The mean agrees with numpy."""
        assert mean(SAMPLE) == pytest.approx(float(np.mean(SAMPLE)), rel=1e-15)

    def test_the_variance_matches_numpy(self) -> None:
        """The sample variance agrees with numpy at ddof 1."""
        assert variance(SAMPLE) == pytest.approx(float(np.var(SAMPLE, ddof=1)), rel=1e-15)
        assert stdev(SAMPLE) == pytest.approx(float(np.std(SAMPLE, ddof=1)), rel=1e-15)

    def test_skewness_and_kurtosis_match_scipy(self) -> None:
        """The biased skewness and excess kurtosis agree with scipy."""
        assert skewness(SAMPLE) == pytest.approx(float(reference.skew(SAMPLE)), rel=1e-12)
        assert kurtosis(SAMPLE) == pytest.approx(float(reference.kurtosis(SAMPLE)), rel=1e-12)

    @pytest.mark.parametrize("q", [0.0, 0.25, 0.5, 0.9, 1.0])
    def test_quantiles_match_numpy(self, q: float) -> None:
        """Quantiles agree with numpy's linear interpolation."""
        assert quantile(SAMPLE, q) == pytest.approx(float(np.quantile(SAMPLE, q)), rel=1e-12)

    def test_the_summary_reports_every_number(self) -> None:
        """The summary carries count, spread, quartiles and shape."""
        summary = describe(SAMPLE)
        assert summary.count == len(SAMPLE)
        assert summary.minimum <= summary.q1 <= summary.median <= summary.q3 <= summary.maximum
        assert summary.to_dict()["median"] == pytest.approx(float(np.median(SAMPLE)))


class TestHypothesisTests:
    """Every test's statistic and p-value agree with scipy."""

    def test_a_one_sample_t_test_matches_scipy(self) -> None:
        """The one-sample t test agrees on statistic and p-value."""
        expected = reference.ttest_1samp(SAMPLE, 14.0)
        result = t_test_one_sample(SAMPLE, 14.0)
        assert result.statistic == pytest.approx(float(expected.statistic), rel=1e-12)
        assert result.p_value == pytest.approx(float(expected.pvalue), rel=1e-12)

    def test_a_welch_t_test_matches_scipy(self) -> None:
        """Welch's two-sample test agrees on statistic, p-value and degrees of freedom."""
        expected = reference.ttest_ind(SAMPLE, OTHER, equal_var=False)
        result = t_test_two_sample(SAMPLE, OTHER)
        assert result.statistic == pytest.approx(float(expected.statistic), rel=1e-12)
        assert result.p_value == pytest.approx(float(expected.pvalue), rel=1e-12)
        assert result.df == pytest.approx(float(expected.df), rel=1e-12)

    def test_a_pooled_t_test_matches_scipy(self) -> None:
        """The pooled test agrees on statistic and p-value."""
        expected = reference.ttest_ind(SAMPLE, OTHER, equal_var=True)
        result = t_test_two_sample(SAMPLE, OTHER, equal_variance=True)
        assert result.statistic == pytest.approx(float(expected.statistic), rel=1e-12)
        assert result.p_value == pytest.approx(float(expected.pvalue), rel=1e-12)

    def test_a_paired_t_test_matches_scipy(self) -> None:
        """The paired test agrees on statistic and p-value."""
        expected = reference.ttest_rel(SAMPLE, THIRD)
        result = t_test_paired(SAMPLE, THIRD)
        assert result.statistic == pytest.approx(float(expected.statistic), rel=1e-12)
        assert result.p_value == pytest.approx(float(expected.pvalue), rel=1e-12)

    def test_a_one_sided_test_matches_scipy(self) -> None:
        """A one-sided alternative agrees with scipy's one-sided p-value."""
        expected = reference.ttest_1samp(SAMPLE, 14.0, alternative="greater")
        result = t_test_one_sample(SAMPLE, 14.0, alternative="greater")
        assert result.p_value == pytest.approx(float(expected.pvalue), rel=1e-12)

    def test_chi_square_independence_matches_scipy(self) -> None:
        """Pearson's chi-square agrees on statistic and p-value without correction."""
        table = [[12, 7, 5], [8, 13, 11], [10, 9, 14]]
        expected = reference.chi2_contingency(np.array(table), correction=False)
        result = chi_square_independence(table)
        assert result.statistic == pytest.approx(float(expected.statistic), rel=1e-12)
        assert result.p_value == pytest.approx(float(expected.pvalue), rel=1e-12)
        assert result.df == float(expected.dof)

    def test_mann_whitney_matches_scipy_without_continuity_correction(self) -> None:
        """The U statistic and the asymptotic p-value agree with scipy."""
        expected = reference.mannwhitneyu(
            SAMPLE, OTHER, alternative="two-sided", method="asymptotic", use_continuity=False
        )
        result = mann_whitney(SAMPLE, OTHER)
        assert result.statistic == pytest.approx(float(expected.statistic), rel=1e-12)
        assert result.p_value == pytest.approx(float(expected.pvalue), rel=1e-9)

    def test_anova_matches_scipy(self) -> None:
        """One-way ANOVA agrees on F and on the p-value."""
        expected = reference.f_oneway(SAMPLE, OTHER, THIRD)
        result = anova_one_way([SAMPLE, OTHER, THIRD])
        assert result.statistic == pytest.approx(float(expected.statistic), rel=1e-12)
        assert result.p_value == pytest.approx(float(expected.pvalue), rel=1e-12)


class TestRefusals:
    """Inputs that cannot produce a number are refused with a reason."""

    def test_a_single_observation_cannot_be_tested(self) -> None:
        """One value has no variance, so the t test refuses."""
        with pytest.raises(ValueError, match="two observations"):
            t_test_one_sample([1.0], 0.0)

    def test_a_constant_sample_is_refused(self) -> None:
        """A sample with no variation has an undefined t statistic."""
        with pytest.raises(ValueError, match="no variation"):
            t_test_one_sample([5.0, 5.0, 5.0], 5.0)

    def test_a_paired_test_needs_equal_lengths(self) -> None:
        """Unequal paired samples are refused rather than truncated."""
        with pytest.raises(ValueError, match="same length"):
            t_test_paired([1.0, 2.0], [1.0])

    def test_a_thin_table_is_refused(self) -> None:
        """A one-column table is not a contingency table."""
        with pytest.raises(ValueError, match="two rows and two columns"):
            chi_square_independence([[1], [2]])
