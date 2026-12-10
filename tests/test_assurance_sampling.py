"""Sampling: published reliability factors, Clopper-Pearson, and reproducibility."""

from __future__ import annotations

import os
import subprocess
import sys
from decimal import Decimal
from pathlib import Path

import pytest
from scipy import stats as scipy_stats
from statsmodels.stats.proportion import proportion_confint

from omni.analysis.stats import normal_ppf
from omni.assurance.sampling import (
    Sample,
    StratumSample,
    attribute_upper_limit,
    mus_sample,
    mus_upper_limit,
    poisson_cdf,
    project_strata,
    random_sample,
    reliability_factor,
    stratified_sample,
    stratum_seed,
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


class TestStratifiedReproducibility:
    """A recorded seed has to draw the same sample in the next process.

    The per-stratum seed used to be ``seed + hash(name) % 1000``. Python salts
    ``hash()`` on a string per process, so the same seed drew a different sample in
    every run: three runs of the same call produced three different samples. The
    tests below run the draw in fresh interpreters, which is the only way to see it.
    """

    SCRIPT = """
import json
import sys
sys.path.insert(0, {src!r})
from omni.assurance.sampling import stratified_sample

strata = {{"alpha": list(range(500)), "beta": list(range(500)), "gamma": list(range(500))}}
sizes = {{"alpha": 10, "beta": 10, "gamma": 10}}
drawn = stratified_sample(strata, sizes, seed=11)
print(json.dumps({{name: sample.fingerprint() for name, sample in drawn.items()}}, sort_keys=True))
"""

    def _draw_in_a_fresh_process(self) -> str:
        source = str(Path(__file__).resolve().parents[1] / "src")
        environment = dict(os.environ)
        # The interpreter's default: a random salt, which is what a user's run gets.
        environment["PYTHONHASHSEED"] = "random"
        finished = subprocess.run(  # noqa: S603 - a fixed script, no user input
            [sys.executable, "-c", self.SCRIPT.format(src=source)],
            capture_output=True,
            text=True,
            check=True,
            env=environment,
        )
        return finished.stdout.strip()

    def test_two_processes_draw_the_same_strata_from_the_same_seed(self) -> None:
        """The fingerprints match across processes, not only inside one."""
        first = self._draw_in_a_fresh_process()
        second = self._draw_in_a_fresh_process()
        assert first == second

    def test_the_recorded_seed_redraws_the_stratum(self) -> None:
        """The seed printed on the sample is the seed that produces its indexes."""
        drawn = stratified_sample(
            {"كبيرة": list(range(200)), "صغيرة": list(range(200))},
            {"كبيرة": 8, "صغيرة": 8},
            seed=5,
        )
        for name, sample in drawn.items():
            again = random_sample(sample.size, 200, seed=sample.seed)
            assert again.indexes == sample.indexes
            assert sample.seed == stratum_seed(5, name)


class TestStratifiedProjection:
    """The sample's result is projected onto the population it stands for.

    The audit prompt asks for sampling *and* the evaluation of its results. A sample
    with no projection answers "what did I look at", not "what does the ledger hold",
    and the strata are weighted by their size, not averaged as if they were equal.
    """

    def test_a_uniform_error_projects_to_the_population(self) -> None:
        """5 per item over 100 audited items, in a stratum of 1,000, is 5,000."""
        report = project_strata(
            [StratumSample("كبيرة", 1000, tuple([Decimal("5")] * 100))], confidence=0.95
        )
        assert report.projected_misstatement == Decimal("5000.00")
        assert report.strata[0].standard_error == Decimal("0.00")

    def test_the_standard_error_is_the_hand_calculation(self) -> None:
        """200 items, 100 audited, errors of plus and minus two: 28.43 by hand."""
        errors = tuple([Decimal("-2"), Decimal("2")] * 50)
        report = project_strata([StratumSample("صغيرة", 200, errors)])
        assert report.strata[0].standard_error == Decimal("28.43")
        assert report.lower == Decimal("-55.72")
        assert report.upper == Decimal("55.72")

    def test_strata_are_added_not_averaged(self) -> None:
        """Two strata of different sizes add up, so the total is the ledger's total."""
        report = project_strata(
            [
                StratumSample("أ", 1000, tuple([Decimal("5")] * 100)),
                StratumSample("ب", 200, tuple([Decimal("-2"), Decimal("2")] * 50)),
            ]
        )
        assert report.projected_misstatement == Decimal("5000.00")
        assert len(report.strata) == 2
        assert report.to_dict()["projected_misstatement"] == "5000.00"

    def test_a_fully_audited_stratum_carries_no_sampling_error(self) -> None:
        """Every item looked at means nothing left to extrapolate."""
        report = project_strata([StratumSample("كامل", 4, tuple([Decimal("1")] * 4))])
        assert report.strata[0].standard_error == Decimal("0.00")
        assert any("audited in full" in note for note in report.notes)

    def test_the_confidence_widens_the_interval(self) -> None:
        """99% is a wider interval than 90% on the same sample."""
        errors = tuple([Decimal("-2"), Decimal("2")] * 50)
        narrow = project_strata([StratumSample("صغيرة", 200, errors)], confidence=0.90)
        wide = project_strata([StratumSample("صغيرة", 200, errors)], confidence=0.99)
        assert wide.upper > narrow.upper

    def test_every_number_carries_the_method_that_produced_it(self) -> None:
        """The client-facing report explains each figure instead of only showing it."""
        report = project_strata(
            [
                StratumSample("أ", 1000, tuple([Decimal("5")] * 100)),
                StratumSample("كاملة", 3, (Decimal("1"), Decimal("2"), Decimal("3"))),
            ]
        )
        assert len(report.basis) == 2
        assert "mean-per-unit" in report.basis[0]
        assert "audited in full" in report.basis[1]
        assert [stratum.method for stratum in report.strata] == ["mean-per-unit", "full-audit"]
        assert report.to_dict()["basis"] == list(report.basis)

    def test_impossible_input_is_refused(self) -> None:
        """A stratum with one item, or more items than it holds, is not a sample."""
        with pytest.raises(ValueError, match="at least two"):
            project_strata([StratumSample("أ", 100, (Decimal("1"),))])
        with pytest.raises(ValueError, match="more items than it holds"):
            project_strata([StratumSample("أ", 2, tuple([Decimal("1")] * 3))])
        with pytest.raises(ValueError, match="at least one stratum"):
            project_strata([])

    def test_the_normal_quantile_matches_scipy(self) -> None:
        """The z the interval is built on comes from our own distribution function."""
        for probability in (0.5, 0.9, 0.95, 0.975, 0.995):
            assert normal_ppf(probability) == pytest.approx(
                scipy_stats.norm.ppf(probability), abs=1e-9
            )
