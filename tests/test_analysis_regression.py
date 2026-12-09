"""Ordinary least squares checked against statsmodels on the same data."""

from __future__ import annotations

import numpy as np
import pytest
import statsmodels.api as sm

from omni.analysis.regression import ols

X1 = [1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 9.0, 10.0, 11.0, 12.0]
X2 = [5.0, 3.0, 8.0, 1.0, 9.0, 2.0, 7.0, 4.0, 6.0, 10.0, 12.0, 11.0]
Y = [
    2.0 + 1.5 * x1 - 0.8 * x2 + noise
    for x1, x2, noise in zip(
        X1, X2, [0.3, -0.2, 0.5, -0.4, 0.1, 0.2, -0.3, 0.4, -0.1, 0.05, -0.25, 0.35], strict=True
    )
]


def reference_fit() -> object:
    """The same model fitted by statsmodels, with an intercept."""
    design = sm.add_constant(np.column_stack([X1, X2]))
    return sm.OLS(np.array(Y), design).fit()


class TestCoefficients:
    """Every coefficient and its inference match statsmodels."""

    def test_the_estimates_match_statsmodels(self) -> None:
        """Point estimates agree to ten decimal places."""
        fit = ols(Y, {"x1": X1, "x2": X2})
        expected = reference_fit()
        assert fit.coefficient("intercept").estimate == pytest.approx(
            float(expected.params[0]), rel=1e-10
        )
        assert fit.coefficient("x1").estimate == pytest.approx(float(expected.params[1]), rel=1e-10)
        assert fit.coefficient("x2").estimate == pytest.approx(float(expected.params[2]), rel=1e-10)

    def test_the_standard_errors_match_statsmodels(self) -> None:
        """Standard errors agree, which proves the covariance step."""
        fit = ols(Y, {"x1": X1, "x2": X2})
        expected = reference_fit()
        for index, name in enumerate(("intercept", "x1", "x2")):
            assert fit.coefficient(name).std_error == pytest.approx(
                float(expected.bse[index]), rel=1e-9
            )

    def test_the_t_values_and_p_values_match_statsmodels(self) -> None:
        """T statistics and two-sided p-values agree."""
        fit = ols(Y, {"x1": X1, "x2": X2})
        expected = reference_fit()
        for index, name in enumerate(("intercept", "x1", "x2")):
            assert fit.coefficient(name).t_value == pytest.approx(
                float(expected.tvalues[index]), rel=1e-9
            )
            assert fit.coefficient(name).p_value == pytest.approx(
                float(expected.pvalues[index]), rel=1e-6
            )

    def test_the_fit_statistics_match_statsmodels(self) -> None:
        """R squared, adjusted R squared and the residual standard error agree."""
        fit = ols(Y, {"x1": X1, "x2": X2})
        expected = reference_fit()
        assert fit.r_squared == pytest.approx(float(expected.rsquared), rel=1e-10)
        assert fit.adjusted_r_squared == pytest.approx(float(expected.rsquared_adj), rel=1e-10)
        assert fit.residual_std_error == pytest.approx(float(np.sqrt(expected.mse_resid)), rel=1e-9)

    def test_the_residuals_sum_to_zero(self) -> None:
        """A model with an intercept has residuals that sum to zero."""
        fit = ols(Y, {"x1": X1, "x2": X2})
        assert abs(sum(fit.residuals)) < 1e-9

    def test_a_single_predictor_matches_statsmodels(self) -> None:
        """The simple regression case agrees as well."""
        expected = sm.OLS(np.array(Y), sm.add_constant(np.array(X1))).fit()
        fit = ols(Y, {"x1": X1})
        assert fit.coefficient("x1").estimate == pytest.approx(float(expected.params[1]), rel=1e-10)
        assert fit.r_squared == pytest.approx(float(expected.rsquared), rel=1e-10)


class TestRefusals:
    """Inputs that cannot be fitted are refused with a reason."""

    def test_a_collinear_predictor_is_refused(self) -> None:
        """A predictor that is a copy of another makes the design singular."""
        with pytest.raises(ValueError, match="singular or collinear"):
            ols(Y, {"x1": X1, "x1_copy": X1})

    def test_mismatched_lengths_are_refused(self) -> None:
        """A predictor of a different length is refused, not truncated."""
        with pytest.raises(ValueError, match="same length"):
            ols(Y, {"x1": X1[:-1]})

    def test_too_few_observations_are_refused(self) -> None:
        """More parameters than observations is not a fit."""
        with pytest.raises(ValueError, match="more observations"):
            ols([1.0, 2.0], {"x1": [1.0, 2.0], "x2": [2.0, 3.0]})
